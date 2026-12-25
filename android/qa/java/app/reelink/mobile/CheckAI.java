package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.net.Uri;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.net.*;
import java.util.zip.*;
import org.json.*;

/** Private in-process API fixture; no external service, credentials or user content. */
final class CheckAI implements AutoCloseable {
    final ServerSocket listener;
    final Probe test;
    volatile int text,audio,vision,questions;
    volatile String error;
    CheckAI(Probe p) throws Exception {
        test=p;
        listener=new ServerSocket(0,6,InetAddress.getByName("127.0.0.1"));
        new Thread(()->{
            while(!listener.isClosed()) {
                try(Socket s=listener.accept()) { s.setSoTimeout(9000); serve(s); }
                catch(Throwable e){ if(!listener.isClosed())error=e.toString(); }
            }
        },"mock-api").start();
    }
    @Override public void close() throws Exception { listener.close(); }
    void serve(Socket socket) throws Exception {
        BufferedInputStream in=new BufferedInputStream(socket.getInputStream());
        ByteArrayOutputStream b=new ByteArrayOutputStream();
        int trailer=0;
        while(b.size()<8192){
            int v=in.read();if(v<0)throw new EOFException();b.write(v);trailer=(trailer<<8)|v;
            if(trailer==0x0d0a0d0a)break;
        }
        String headers=b.toString("UTF-8");
        if(!headers.contains("Bearer test-mobile-fixture"))throw new AssertionError("Authentication");
        int len=0;
        for(String line:headers.split("\r\n"))if(line.toLowerCase().startsWith("content-length:"))len=Integer.parseInt(line.split(":")[1].trim());
        if(len>12000000)throw new AssertionError("size");
        byte[] data=new byte[len];
        new DataInputStream(in).readFully(data);
        String body=new String(data,StandardCharsets.UTF_8);
        JSONObject reply;
        if(headers.startsWith("GET /v1/models")) reply=obj("data",new JSONArray().put(obj("id","ink-fixture")));
        else if(headers.startsWith("POST /v1/audio/transcriptions")){
            audio++;
            if(!body.contains("multipart")&&!body.contains("filename="))throw new AssertionError("speech payload");
            reply=obj("text","测试转写","segments",new JSONArray().put(obj("start",0,"end",1,"text","测试转写")));
        }else{
            JSONObject note;
            if(body.contains("image_url")){
                vision++;
                JSONArray captions=new JSONArray();
                for(int i=1;i<=20;i++)captions.put(obj("ref","F"+i,"caption","测试图案"));
                note=obj("frames",captions);
            }else if(body.contains("citations")){
                questions++;
                if(body.contains("PRIVATE_MEMO_CANARY"))throw new AssertionError("memo disclosure");
                note=obj("answer","影墨测试答复","citations",new JSONArray().put("R1"));
            }else{
                text++;
                note=obj("title","影墨验收笔记","summary","从文字生成笔记","points",new JSONArray().put("已提取"),
                    "tags",new JSONArray().put("测试"),"chapters",new JSONArray().put(obj("ref","T1","title","第一章","body","记录")));
            }
            if(headers.startsWith("POST /v1/responses"))reply=obj("output_text",note.toString());
            else if(headers.startsWith("POST /v1/chat/completions"))
                reply=obj("choices",new JSONArray().put(obj("message",obj("content",note.toString()))));
            else throw new AssertionError("route");
        }
        byte[] bytes=reply.toString().getBytes(StandardCharsets.UTF_8);
        OutputStream out=socket.getOutputStream();
        out.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: "+bytes.length+"\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        out.write(bytes);
        out.flush();
    }
    private JSONObject finished(Ink app,JSONObject request) throws Exception {
        String key=app.create(request).getJSONArray("added").getString(0);
        JSONObject t=test.waitFor(app,key);
        test.report("finished",pick(t,"status title stage progress error warning"));
        if(!"completed".equals(t.getString("status")))throw new AssertionError(error+" "+t);
        return t;
    }
    static File video(Ink app)throws Exception {
        File video=new File(app.getCacheDir(),"素材.mp4");
        try(ZipInputStream zip=new ZipInputStream(app.getAssets().open("worker.zip"))){
            for(ZipEntry e;(e=zip.getNextEntry())!=null;) if(e.getName().equals("ink.mp4")){
                Files.write(video.toPath(),Engine.bytes(zip,512000));return video;
            }
        }
        throw new AssertionError("No fixture");
    }
    void run(Ink app,String testName)throws Exception{
        if("speech".equals(testName)){
            File cli=new File(app.getApplicationInfo().nativeLibraryDir,"libwhisper.so");
            Process check=new ProcessBuilder(cli.toString(),"--help").redirectErrorStream(true).start();
            String help=new String(Engine.bytes(check.getInputStream(),100000),StandardCharsets.UTF_8);
            if(check.waitFor()!=0 || !help.contains("--vad"))throw new AssertionError(help);
            test.report("whisper","cli + vad");
            File input=new File(app.getFilesDir(),Speech.MODEL);
            if(!input.isFile()) throw new AssertionError("Missing QA model");
            JSONObject model=app.sources.register(Uri.fromFile(input),Speech.MODEL,input.length());
            if(app.speech.ready())app.speech.remove();
            JSONObject row=finished(app,obj("kind","model","sources",new JSONArray().put(model)));
            if(!app.speech.ready())throw new AssertionError("model");
            app.remove(new JSONArray().put(row.getString("id")),false);
            test.report("offline","model verified and installed");
            return;
        }
        File sample=video(app);
        JSONObject ref=app.sources.register(Uri.fromFile(sample),sample.getName(),sample.length());
        JSONObject config=obj("baseUrl","http://127.0.0.1:"+listener.getLocalPort()+"/v1/chat/completions","kind","chat","model","ink-fixture","apiKey","test-mobile-fixture","speech","api","speechModel","ink-asr");
        JSONObject stored=(JSONObject)app.analysis.config("ai.save",config);
        if(!stored.optBoolean("hasKey")||stored.has("apiKey"))throw new AssertionError("vault");
        test.report("api","Validated and sealed");
        JSONObject opts=obj("mode","auto","vision",false,"style","notes","language","zh-Hans");
        try {
            if("silent".equals(testName)){
                put(config,"speech","local");
                app.analysis.config("ai.save",config);
                put(opts,"mode","speech");
                String key=app.create(obj("kind","summary","sources",new JSONArray().put(ref),"options",opts)).getJSONArray("added").getString(0);
                JSONObject t=test.waitFor(app,key);
                test.report("local silence",pick(t,"status error"));
                if(!"failed".equals(t.getString("status")) || !t.optString("error").contains("未识别到有效语音") || audio+text>0)
                    throw new AssertionError("unexpected local transcription outcome");
                app.remove(new JSONArray().put(key),false);
                return;
            }
            if("link".equals(testName)){
                JSONObject row=finished(app,obj("kind","summary","sources",new JSONArray().put(obj("link","http://media.example.org/ink.mp4")),"options",opts));
                String k=row.getString("id");
                JSONObject note=app.notes.get(k);
                if(audio!=1 || text<1 || !"speech".equals(note.optString("source")))throw new AssertionError("link material "+note);
                for(String fmt:new String[]{"md","txt","srt"})
                    test.report("export "+fmt,app.notes.export(k,"1\\n00:00:00,000 --> 00:00:01,500\\nFixture\\n",fmt));
                app.notes.delete(k);app.remove(new JSONArray().put(k),false);
                return;
            }
            if("vision".equals(testName)){
                put(opts,"mode","visual");
                JSONObject row=finished(app,obj("kind","summary","sources",new JSONArray().put(ref),"options",opts));
                JSONObject n=app.notes.get(row.getString("id"));
                if(n.getJSONArray("frames").length()<1||vision<1) throw new AssertionError("missing frames");
                test.report("frames",n.getJSONArray("frames").length());
                app.notes.delete(row.getString("id"));
                app.remove(new JSONArray().put(row.getString("id")),false);
                return;
            }
            if("media".equals(testName)){
                for(String kind:new String[]{"mp3","mp4","cover"}){
                    JSONObject row=finished(app,obj("kind","convert","sources",new JSONArray().put(ref),"format",kind));
                    app.media.view(row,0,false);
                    app.remove(new JSONArray().put(row.getString("id")),true);
                }
                File subtitle=new File(app.getCacheDir(),"字幕.srt");
                Files.write(subtitle.toPath(),"1\n00:00:00,000 --> 00:00:01,000\n这是字幕。\n\n".getBytes(StandardCharsets.UTF_8));
                JSONObject srt=app.sources.register(Uri.fromFile(subtitle),"字幕.srt",subtitle.length());
                JSONObject sub=finished(app,obj("kind","convert","sources",new JSONArray().put(srt),"format","srt"));
                app.remove(new JSONArray().put(sub.getString("id")),true);
                JSONObject text=finished(app,obj("kind","summary","sources",new JSONArray().put(ref),"caption",srt,"options",opts));
                if(audio>0)throw new AssertionError("speech should not run");
                put(opts,"mode","speech");
                JSONObject speech=finished(app,obj("kind","summary","sources",new JSONArray().put(ref),"options",opts));
                if(audio!=1)throw new AssertionError("ASR");
                for(JSONObject row:new JSONObject[]{text,speech}){
                    app.notes.delete(row.getString("id"));
                    app.remove(new JSONArray().put(row.getString("id")),false);
                }
                test.report("conversion","mp4 + mp3 + srt + cover, captions and API transcription");
                return;
            }
            JSONArray models=(JSONArray)app.analysis.config("ai.models",stored);
            if(!"ink-fixture".equals(models.getString(0)))throw new AssertionError(models);
            put(stored,"kind","responses");
            test.report("responses",app.analysis.config("ai.test",stored));
            JSONObject task=finished(app,obj("kind","summary","text","验收视频文字。影墨测试答复。","options",opts));
            String key=task.getString("id");
            JSONObject note=app.notes.get(key);
            if(!"从文字生成笔记".equals(note.getString("summary")))throw new AssertionError(note);
            app.notes.edit(obj("id",key,"favorite",true,"memo","PRIVATE_MEMO_CANARY"));
            if(app.notes.list("PRIVATE_MEMO_CANARY").length()<1)throw new AssertionError("search");
            JSONObject response=app.analysis.ask(obj("id",key,"question","影墨的答复是什么？"));
            if(!response.getJSONArray("chat").getJSONObject(1).getString("content").contains("测试答复"))throw new AssertionError(response);
            test.report("knowledge","edit / favorite / search / ask OK");
            if(error!=null||questions!=1||text<2)throw new AssertionError(error);
            JSONObject pending=app.analysis.planned(obj("options",opts),ref);
            app.analysis.config("ai.clear",obj());
            boolean blocked=false;
            try{app.analysis.run(pending,app.getCacheDir(),new Engine.Stop(),v->{});}
            catch(IllegalStateException e){blocked=e.getMessage().contains("更改");}
            if(!blocked)throw new AssertionError("changed endpoint was used");
            app.notes.delete(key);app.remove(new JSONArray().put(key),false);
            test.report("endpoint change","blocked");
        } finally { app.analysis.config("ai.clear",obj());sample.delete(); }
    }
}
