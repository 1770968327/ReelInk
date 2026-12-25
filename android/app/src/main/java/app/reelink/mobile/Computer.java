package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.os.Build;
import android.os.SystemClock;
import java.io.*;
import java.security.SecureRandom;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Consumer;
import org.json.*;

/** Device pairing, private network commands and streaming transfers. No bearer is exposed to JS. */
final class Computer {
    private final Ink app;
    private final Map<String,Engine.Stop> requests=new ConcurrentHashMap<>();
    private final Object pairing=new Object();
    private JSONObject pending;
    private long until;
    Computer(Ink app){this.app=app;}

    private JSONObject peer() throws Exception {
        String saved=app.vault.read("computer");
        if(saved.isEmpty())throw new IllegalStateException("请先与电脑配对。");
        return new JSONObject(saved);
    }
    private JSONObject view() throws Exception {
        if(!app.vault.has("computer"))return obj("paired",false);
        JSONObject data=pick(peer(),"host port id");
        put(data,"paired",true);
        return data;
    }
    private JSONObject pair(String code)throws Exception{
        synchronized(pairing) {
            if(app.vault.has("computer"))throw new IllegalStateException("请先解除当前电脑的配对。");
            pending=null;
            JSONObject data=Wire.invitation(code);
            String ticket=data.getString("ticket");data.remove("ticket");
            byte[] bytes=new byte[32];new SecureRandom().nextBytes(bytes);
            put(data,"key",Wire.hex(bytes));
            JSONObject result=(JSONObject)Wire.send(data,"pair",obj("ticket",ticket,"name",Build.MODEL),new Engine.Stop());
            String check=result.getString("check");
            if(!check.matches("[0-9]{6}"))throw new IllegalStateException(Wire.INVALID);
            put(data,"id",result.getString("id"));
            pending=data;
            until=SystemClock.elapsedRealtime()+95000;
            return obj("check",check,"host",data.getString("host"));
        }
    }
    private JSONObject check() throws Exception {
        synchronized(pairing){
            if(pending==null || SystemClock.elapsedRealtime()>=until){
                pending=null;
                throw new IllegalStateException("配对已超时，请在电脑上刷新二维码。");
            }
            JSONObject result;
            try {result=(JSONObject)Wire.send(pending,"check",obj(),new Engine.Stop());}
            catch(Wire.Unpaired e){pending=null;throw new IllegalStateException("电脑已拒绝或申请已过期，请重新扫码。");}
            if(!result.optBoolean("approved"))return obj("paired",false);
            if(!pending.getString("id").equals(result.optString("id")))throw new IllegalStateException(Wire.INVALID);
            app.vault.save("computer",pending.toString());
            pending=null;
            return view();
        }
    }
    private JSONObject forget(boolean revoke) throws Exception {
        synchronized(pairing){
            if(revoke){
                try{Wire.send(peer(),"unpair",obj(),new Engine.Stop());}
                catch(Wire.Unpaired ignored){}
            }
            pending=null;
            app.vault.save("computer","");
            for(Engine.Stop task:requests.values()) task.stop();
            return view();
        }
    }
    Object route(String op,JSONObject p) throws Exception{
        String key=p.optString("key",id());
        if(!key.matches("[a-zA-Z0-9_-]{1,80}"))throw new IllegalArgumentException("任务编号无效。");
        switch(op){
            case "pc.view":return view();
            case "pc.export":return app.notes.exportNamed(p.getString("title"),p.getString("text"),p.getString("format"));
            case "pc.pair":return pair(p.getString("code"));
            case "pc.check":return check();
            case "pc.cancel":synchronized(pairing){pending=null;}return true;
            case "pc.unpair":case "pc.forget":
                if(app.transferring())throw new IllegalStateException("请先等待传输完成，或取消传输任务。");
                return forget(op.equals("pc.unpair"));
            case "pc.stop":{
                Engine.Stop task=requests.get(key); if(task!=null)task.stop();
                return true;
            }
        }
        String action=op.substring(3);
        if(!oneOf(action,"links","state","inspect","add","action","change","cache","publish",
                "ai.start","ai.edit","ai.action","ai.ask","ai.search","ai.image","ai.note"))throw new IllegalArgumentException("不支持的电脑操作。");
        Engine.Stop task=new Engine.Stop();
        if(requests.size()>=6 || requests.putIfAbsent(key,task)!=null)throw new IllegalStateException("还有请求正在处理，请稍后重试。");
        try {
            JSONObject payload=copy(p);
            payload.remove("key");
            JSONObject remote=peer();
            if(action.equals("change")) return change(remote,payload,task);
            if(action.equals("cache")) return new NoteSync(app,remote,task).cache(payload);
            if(action.equals("publish")) return new NoteSync(app,remote,task).publish(payload);
            return Wire.send(remote,action,payload,task);
        } finally { requests.remove(key); }
    }
    // A change of network must prove continuity of both the TLS identity and the pairing.
    private JSONObject change(JSONObject candidate,JSONObject req,Engine.Stop task)throws Exception{
        String host=req.getString("host").trim();
        Wire.address(host);
        int port=Wire.port(req.getInt("port"));
        merge(candidate,obj("host",host,"port",port));
        JSONObject reply=(JSONObject)Wire.send(candidate,"check",obj(),task);
        if(!reply.optBoolean("approved")||!candidate.getString("id").equals(reply.optString("id")))
            throw new IllegalStateException(Wire.CHANGED);
        synchronized(pairing){
            task.check();
            if(!peer().getString("id").equals(candidate.getString("id")))throw new IllegalStateException(Wire.CHANGED);
            app.vault.save("computer",candidate.toString());
            return view();
        }
    }
    JSONObject plan(String kind,JSONObject source)throws Exception{
        JSONObject remote=peer();
        JSONObject task=obj("id",id(),"kind",kind,"platform","local","createdAt",now(),
            "progress",0,"downloaded",0,"quality","best","author","","computer",remote.getString("id"));
        if("push".equals(kind)) {
            JSONObject doc=app.sources.describe(source);
            long size=doc.optLong("size");
            if(size<=0||size>Wire.LIMIT)throw new IllegalArgumentException("请选择已下载到手机、大小明确且不超过 16 GB 的文件。");
            String name=doc.getString("name");
            if(!Arrays.asList(Sources.TYPES.split(" ")).contains(Media.extension(name)))
                throw new IllegalArgumentException("可发送视频、音频、字幕或 TXT 文件。");
            merge(task,obj("source",doc,"total",size,"title",name,"format",Media.extension(name)));
        } else {
            String job=source.getString("id");
            if(job.length()>80 || !job.matches("[0-9a-zA-Z_-]+"))throw new IllegalArgumentException("请重新选择电脑成品。");
            int index=source.optInt("attachment",0);
            if(index<0||index>50)throw new IllegalArgumentException("无效的附件编号。");
            merge(task,obj("attachment",index,"target",job,"title",source.optString("title","电脑成品"),"format",source.optString("format","mp4"),"total",0));
        }
        return task;
    }
    private void stream(InputStream input,OutputStream output,long size,boolean upload,Engine.Stop stop,Consumer<JSONObject> report)throws Exception {
        byte[] chunk=new byte[131072];
        long started=SystemClock.elapsedRealtime(),last=0,n=0;
        String stage=upload?"发送到电脑":"接收到手机";
        while(n<size){
            stop.check();
            int k=input.read(chunk,0,(int)Math.min(size-n,chunk.length));
            if(k<0)throw new IllegalStateException("文件不完整，请检查原文件后重试。");
            stop.check();
            if(upload && n==0) {
                String header=new String(chunk,0,Math.min(256,k),java.nio.charset.StandardCharsets.UTF_8).replace("\ufeff","").trim();
                if(header.startsWith("# Netscape HTTP Cookie File")||header.startsWith("# HTTP Cookie File")||header.startsWith("-----BEGIN "))
                    throw new IllegalArgumentException("请不要把 Cookie 或密钥文件作为素材发送。");
            }
            output.write(chunk,0,k);
            n+=k;
            long now=SystemClock.elapsedRealtime();
            if(now-last>400||n==size){
                last=now;
                report.accept(obj("stage",stage,"total",size,"downloaded",n,"speed",n*1000/Math.max(100,now-started),"progress",n*98.0/size));
            }
        }
        output.flush();
        stop.check();
    }
    JSONObject transfer(JSONObject task,File folder,Engine.Stop stop,Consumer<JSONObject> report)throws Exception{
        JSONObject remote=peer();
        if(!remote.getString("id").equals(task.optString("computer")))throw new IllegalStateException("配对设备已改变，请重新选择文件。");
        report.accept(obj("stage","连接电脑","progress",0));
        if("push".equals(task.optString("kind"))){
            JSONObject doc=task.getJSONObject("source");
            long length=doc.getLong("size");
            try(InputStream input=new BufferedInputStream(app.sources.stream(doc,0),131072);
                Wire wire=new Wire(remote,"push",pick(doc,"name size"),stop)){
                if(!((JSONObject)wire.receive()).optBoolean("ready"))throw new IllegalStateException(Wire.INVALID);
                stream(input,wire.out,length,true,stop,report);
                JSONObject info=(JSONObject)wire.receive();
                if(info.getLong("size")!=length)throw new IllegalStateException("请在电脑上核对文件。");
                return obj("receipt",info.getString("id"),"title",info.getString("name"));
            }
        }
        try(Wire wire=new Wire(remote,"pull",obj("id",task.getString("target"),"index",task.optInt("attachment")),stop)){
            JSONObject info=(JSONObject)wire.receive();
            String name=Media.safeName(info.getString("name"));
            String ext=Media.extension(name);
            long length=info.getLong("size");
            if(!oneOf(ext,"mp4","mp3","srt","jpg","jpeg","webp","png","avif","gif") || length<=0 || length>Wire.LIMIT)
                throw new IllegalArgumentException("不支持该电脑成品的格式或大小。");
            if(folder.getUsableSpace()<length+8*1024*1024)throw new IllegalStateException("手机存储空间不足。");
            File file=new File(folder,name);
            if(!file.createNewFile())throw new IllegalStateException("临时文件仍在使用中，请稍后重试。");
            try(OutputStream output=new FileOutputStream(file)){
                stream(wire.in,output,length,false,stop,report);
            }
            String format=oneOf(ext,"mp4","mp3","srt")?ext:"cover";
            return obj("path",file.toString(),"format",format,"title",name);
        }
    }
}
