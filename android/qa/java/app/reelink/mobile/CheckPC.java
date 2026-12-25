package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.net.Uri;
import android.util.Base64;
import com.google.zxing.PlanarYUVLuminanceSource;
import java.io.*;
import java.security.MessageDigest;
import java.util.*;
import org.json.*;

/** Only the dedicated disposable emulator and a loopback QA server are used. */
final class CheckPC {
    final Probe test;
    final Ink app;
    CheckPC(Probe p, Ink a){test=p;app=a;}
    String qr(){
        String[] parts=test.args.getString("qr").split("_",2);
        int n=Integer.parseInt(parts[0]);
        byte[] bits=Base64.decode(parts[1],Base64.URL_SAFE);
        int w=n*7;
        byte[] pixels=new byte[w*w];
        for(int y=0;y<w;y++)for(int x=0;x<w;x++){
            int index=y/7*n+x/7;
            pixels[y*w+x]=(byte)((bits[index/8]&(1<<(index%8)))==0?255:0);
        }
        String code=ScanActivity.parse(new PlanarYUVLuminanceSource(pixels,w,w,0,0,w,w,false));
        if(code==null||!code.startsWith("reelink1|127.0.0.1|"))throw new AssertionError("QA QR");
        test.report("qr","desktop matrix decoded via ZXing");
        return code.replace("|127.0.0.1|","|10.0.2.2|");
    }
    JSONObject ask(String op,JSONObject p)throws Exception{
        return (JSONObject)app.computer.route("pc."+op,p);
    }
    void enroll()throws Exception{
        ask("forget",obj());
        String code=qr();
        String pin=Wire.invitation(code).getString("pin");
        String wrong=code.replace(pin,(pin.charAt(0)=='0'?"1":"0")+pin.substring(1));
        boolean blocked=false;
        try{ask("pair",obj("code",wrong));}
        catch(IllegalStateException e){blocked=Wire.CHANGED.equals(e.getMessage());}
        if(!blocked)throw new AssertionError("wrong peer identity");
        test.report("identity","unmatched desktop refused");
        JSONObject result=ask("pair",obj("code",code));
        test.report("digits",result.getString("check"));
        for(int i=0;i<40;i++){
            Thread.sleep(500);
            if(ask("check",obj()).optBoolean("paired"))break;
        }
        JSONObject view=ask("view",obj());
        if(view.has("key")||view.has("pin")||!view.getBoolean("paired"))throw new AssertionError("pairing");
        JSONObject state=ask("state",obj());
        if(state.has("cookies")||state.has("baseUrl")||state.has("directory")||state.toString().contains("apiKey"))throw new AssertionError("oversharing");
        test.report("computer",state.optString("version"));
        JSONArray links=(JSONArray)app.computer.route("pc.links",obj("text","BV1xx411c7mD https://youtu.be/abcdefghijk"));
        if(links.length()!=2)throw new AssertionError("links");
    }
    JSONObject transfer(String kind,JSONObject source)throws Exception{
        String key=app.create(obj("kind",kind,"sources",new JSONArray().put(source))).getJSONArray("added").getString(0);
        JSONObject result=test.waitFor(app,key);
        test.report(kind,pick(result,"status error total"));
        if(!"completed".equals(result.optString("status")))throw new AssertionError(kind);
        return result;
    }
    JSONObject completed(String id)throws Exception{
        for(int i=0;i<120;i++){
            JSONObject s=ask("state",obj());
            JSONArray items=s.getJSONArray("items");
            for(int n=0;n<items.length();n++){
                JSONObject item=items.getJSONObject(n);
                if(!id.equals(item.getString("id")))continue;
                if(item.has("path")||item.has("url"))throw new AssertionError("file path");
                if("failed".equals(item.getString("status")))throw new AssertionError(item.getString("error"));
                if("completed".equals(item.getString("status")))return item;
            }
            Thread.sleep(500);
        }
        throw new AssertionError("timeout");
    }
    JSONObject job(String key)throws Exception{
        for(int i=0;i<120;i++){
            JSONArray jobs=ask("state",obj("ai",true)).getJSONArray("jobs");
            for(int j=0;j<jobs.length();j++){
                JSONObject n=jobs.getJSONObject(j);
                if(!key.equals(n.getString("id")))continue;
                if("failed".equals(n.getString("status")))throw new AssertionError(n.optString("error"));
                if("completed".equals(n.getString("status")))return ask("ai.note",obj("id",key));
            }
            Thread.sleep(450);
        }
        throw new AssertionError("summary timeout");
    }
    void checkCLI(JSONArray profiles)throws Exception{
        for(int i=0;i<profiles.length();i++){
            JSONObject service=profiles.getJSONObject(i);
            if(!"codex".equals(service.optString("kind")))continue;
            if(!"fixture-cli".equals(service.optString("model")))throw new AssertionError("Expected CLI fixture");
            File f=File.createTempFile("qa-ink",".srt",app.getCacheDir());
            try{
                String srt="1\n00:00:00,200 --> 00:00:01,200\n字幕提示，先观察彩色色块。\n\n";
                java.nio.file.Files.write(f.toPath(),srt.getBytes(java.nio.charset.StandardCharsets.UTF_8));
                JSONObject source=app.sources.register(Uri.fromFile(f),f.getName(),f.length());
                JSONObject sent=transfer("push",source);
                JSONObject opts=obj("mode","subtitle","profile",service.getString("id"),"vision",false,"style","notes","language","zh-Hans");
                JSONObject started=ask("ai.start",obj("receipt",sent.getString("receipt"),"options",opts));
                JSONObject note=job(started.getJSONArray("added").getString(0));
                if(!note.getString("summary").contains("彩色测试图案"))throw new AssertionError("CLI result");
                test.report("desktopCLI","Android selection -> CLI -> loopback response -> Android note");
                app.remove(new JSONArray().put(sent.getString("id")),false);
            }finally{f.delete();}
        }
    }
    void runAI()throws Exception{
        enroll();
        File sample=CheckAI.video(app);
        try{
            JSONObject peer=ask("view",obj());
            JSONObject addr=pick(peer,"host port");
            boolean blocked=false;
            try{ask("change",obj("host","203.0.113.1","port",24682));}
            catch(IllegalArgumentException expected){blocked=true;}
            if(!blocked||!ask("change",addr).getString("id").equals(peer.getString("id")))throw new AssertionError("change");
            test.report("network","public refused, paired identity retained");
            JSONObject state=ask("state",obj("ai",true));
            if(!state.getBoolean("allowed") || state.getJSONArray("profiles").length()<2 ||
                state.toString().contains("apiKey") || state.toString().contains("baseUrl"))throw new AssertionError("private");
            JSONObject ref=app.sources.register(Uri.fromFile(sample),sample.getName(),sample.length());
            JSONObject sent=transfer("push",ref);
            JSONObject opts=state.getJSONObject("settings");
            String profile=opts.getString("profile");
            put(opts,"mode","visual");
            JSONObject start=ask("ai.start",obj("receipt",sent.getString("receipt"),"options",opts));
            String key=start.getJSONArray("added").getString(0);
            JSONObject note=job(key);
            String frame=note.getJSONArray("frames").getJSONObject(0).getString("file");
            if(note.has("sourceUrl")||note.has("path"))throw new AssertionError("private note");
            test.report("vision",note.getJSONArray("frames").length());
            JSONObject answer=ask("ai.ask",obj("ids",new JSONArray().put(key),"question","画面中有什么？","profile",profile));
            if(!answer.getString("answer").contains("色块"))throw new AssertionError("ask");
            JSONObject cache=ask("cache",obj("id",key,"pictures",true));
            String id=cache.getString("id");
            if(!ask("cache",obj("id",key,"pictures",true)).optBoolean("exists"))throw new AssertionError("duplicate");
            JSONObject local=app.notes.get(id);
            if(!app.notes.image(id,frame).startsWith("data:image/jpeg;base64,") || local.getJSONArray("chat").length()<2)
                throw new AssertionError("offline image or conversation");
            local=app.notes.edit(obj("id",id,"memo","手机验收","favorite",true));
            local=ask("publish",pick(local,"id updatedAt"));
            JSONObject read=ask("ai.note",obj("id",key));
            if(!read.optBoolean("favorite")||!"手机验收".equals(read.optString("memo")))throw new AssertionError("edits");
            JSONObject edit=pick(read,"id updatedAt");
            put(edit,"memo","电脑修改");
            ask("ai.edit",edit);
            boolean conflict=false;
            try{ask("publish",pick(local,"id updatedAt"));}
            catch(IllegalStateException ex){conflict=ex.getMessage().contains("未覆盖");}
            if(!conflict)throw new AssertionError("stale edit");
            JSONObject newer=ask("cache",obj("id",key));
            if(newer.getString("id").equals(id)||!"手机验收".equals(app.notes.get(id).optString("memo")))throw new AssertionError("overwrite");
            app.notes.delete(newer.getString("id"));
            JSONObject req=pick(local,"id updatedAt");
            put(req,"asCopy",true);
            local=ask("publish",req);
            String clone=local.getString("remoteId");
            JSONObject fresh=ask("ai.note",obj("id",clone));
            if(clone.equals(key)||!fresh.getString("memo").isEmpty()||fresh.getJSONArray("chat").length()!=0
                ||fresh.getJSONArray("segments").length()!=0)throw new AssertionError("private copy");
            req=pick(local,"id updatedAt");
            merge(req,obj("asCopy",true,"personal",true,"transcript",true));
            local=ask("publish",req);
            fresh=ask("ai.note",obj("id",local.getString("remoteId")));
            if(!fresh.getString("memo").equals("手机验收") || fresh.getJSONArray("chat").length()!=2)
                throw new AssertionError("complete copy");
            if(((JSONArray)app.computer.route("pc.ai.search",obj("query","手机验收"))).length()<1)throw new AssertionError("search");
            if(!"电脑修改".equals(ask("ai.note",obj("id",key)).optString("memo")))throw new AssertionError("lost edit");
            test.report("notes","Q&A, offline frames, dedup, edit conflict, private and full copy, search");
            checkCLI(state.getJSONArray("profiles"));
            app.remove(new JSONArray().put(sent.getString("id")),false);
            if(ask("unpair",obj()).getBoolean("paired"))throw new AssertionError("unpair");
            if(!app.notes.get(id).getString("memo").equals("手机验收"))throw new AssertionError("offline");
            app.notes.delete(id);
        }finally{
            sample.delete();
            if(ask("view",obj()).optBoolean("paired"))ask("unpair",obj());
        }
    }
    void runWeb()throws Exception{
        enroll();
        try {
            JSONArray rows=(JSONArray)app.computer.route("pc.inspect",obj("url",Probe.SAMPLE,"playlist",false));
            JSONObject item=rows.getJSONObject(0);
            merge(item,obj("format","mp4","quality","best","cover",false,"subtitles",false));
            JSONObject added=ask("add",obj("items",new JSONArray().put(item),"summary",false));
            JSONObject finished=completed(added.getJSONArray("added").getString(0));
            JSONObject task=transfer("pull",finished);
            try(InputStream in=app.sources.stream(obj("taskId",task.getString("id")),0)){
                byte[] buf=Engine.bytes(in,4*1024*1024);
                if(buf.length<100000 || task.getLong("total")!=buf.length)throw new AssertionError("public transfer");
                test.report("sha256",Wire.hex(MessageDigest.getInstance("SHA-256").digest(buf)));
            }finally{app.remove(new JSONArray().put(task.getString("id")),true);}
        }finally{ask("unpair",obj());}
    }
    void run()throws Exception{
        enroll();
        File sample=CheckAI.video(app);
        try{
            JSONObject ref=app.sources.register(Uri.fromFile(sample),sample.getName(),sample.length());
            JSONObject sent=transfer("push",ref);
            JSONObject token=obj("receipt",sent.getString("receipt"));
            JSONArray clips=(JSONArray)app.computer.route("pc.inspect",token);
            if(clips.length()<1||clips.getJSONObject(0).has("url"))throw new AssertionError("receipt");
            put(token,"format","mp4");
            JSONObject first=ask("add",obj("items",new JSONArray().put(token)));
            String key=first.getJSONArray("added").getString(0);
            JSONObject converted=completed(key);
            JSONObject task=transfer("pull",converted);
            app.media.view(task,0,false);
            byte[] buf;
            try(InputStream in=app.sources.stream(obj("taskId",task.getString("id")),0)){
                buf=Engine.bytes(in,2048*1024);
            }
            test.report("sha256",Wire.hex(MessageDigest.getInstance("SHA-256").digest(buf)));
            if(buf.length!=task.optLong("total")||buf.length<1000)throw new AssertionError("pull length");
            app.remove(new JSONArray().put(sent.getString("id")).put(task.getString("id")),true);
            test.report("remote","upload -> inspect -> convert -> download -> open -> cleanup");
        }finally{
            sample.delete();
            if(ask("unpair",obj()).getBoolean("paired"))throw new AssertionError("unpair");
        }
    }
}
