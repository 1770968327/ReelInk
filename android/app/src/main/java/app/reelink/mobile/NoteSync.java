package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.util.Base64;
import java.io.File;
import java.nio.file.Files;
import org.json.*;

/** Explicit copies only. Never serialize a local record or credentials to the peer. */
final class NoteSync {
    private final Ink app;
    private final JSONObject remote;
    private final Engine.Stop stop;
    private final String peer;
    private static final String TEXT =
        "title summary points actions tags chapters language style duration mindmap favorite timing source";

    NoteSync(Ink app,JSONObject remote,Engine.Stop stop)throws Exception {
        this.app=app;
        this.remote=remote;
        this.stop=stop;
        this.peer=remote.getString("id");
    }

    private JSONObject note(String key)throws Exception {
        JSONObject n=(JSONObject)Wire.send(remote,"ai.note",obj("id",key),stop);
        if(!key.matches("[a-f0-9]{32}")||!key.equals(n.optString("id"))||n.optString("summary").isEmpty())
            throw new IllegalStateException(Wire.INVALID);
        return n;
    }

    private void picture(String key,String name,File folder)throws Exception {
        if(!name.matches("frame-[0-9]{2}\\.jpg"))throw new IllegalStateException(Wire.INVALID);
        String src=(String)Wire.send(remote,"ai.image",obj("id",key,"file",name),stop);
        String prefix="data:image/jpeg;base64,";
        if(!src.startsWith(prefix)||src.length()>2800000)throw new IllegalStateException("画面不可用，请尝试仅保存文字。");
        byte[] jpeg=Base64.decode(src.substring(prefix.length()),Base64.DEFAULT);
        if(jpeg.length<4 || jpeg.length>=2097152 || jpeg[0]!=(byte)0xff || jpeg[1]!=(byte)0xd8)
            throw new IllegalStateException("画面数据无效，请尝试仅保存文字。");
        Files.write(new File(folder,name).toPath(),jpeg);
    }

    JSONObject cache(JSONObject req)throws Exception {
        String key=req.getString("id");
        JSONObject n=note(key);
        double version=n.getDouble("updatedAt");
        boolean include=req.optBoolean("pictures");
        String existing=app.notes.localCopy(peer,key,version,include);
        if(!existing.isEmpty())return obj("id",existing,"exists",true);
        File folder=new File(app.getCacheDir(),"note-"+id());
        try {
            Engine.mkdir(folder);
            JSONObject local=pick(n,TEXT+" createdAt provider model sourceTitle chat memo segments frames warning");
            JSONArray frames=local.optJSONArray("frames");
            if(frames!=null)for(int i=0;i<frames.length();i++){
                JSONObject frame=frames.getJSONObject(i);
                String name=frame.optString("file","");
                if(include && !name.isEmpty() && i<20)picture(key,name,folder);
                else put(frame,"file","");
            }
            String localId=id();
            merge(local,obj("id",localId,"origin","desktop","peer",peer,
                "remoteId",key,"remoteAt",version,"pictured",include));
            synchronized(app.notes){
                stop.check();
                existing=app.notes.localCopy(peer,key,version,include);
                if(!existing.isEmpty())return obj("id",existing,"exists",true);
                try {app.notes.save(local,folder);}
                catch(Exception e){app.notes.delete(localId);throw e;}
            }
            return obj("id",localId,"exists",false);
        } finally {Engine.remove(folder);}
    }

    JSONObject publish(JSONObject req)throws Exception {
        String key=req.getString("id");
        JSONObject n=app.notes.get(key);
        long version=n.getLong("updatedAt");
        if(req.getLong("updatedAt")!=version)
            throw new IllegalStateException("手机笔记已更新，请重新打开。");
        JSONObject ref;
        if(!req.optBoolean("asCopy") && n.has("remoteId")){
            if(!peer.equals(n.optString("peer")))
                throw new IllegalStateException("这篇笔记关联了另一台电脑，请选择另存副本。");
            JSONObject edits=pick(n,"title memo favorite");
            merge(edits,obj("id",n.getString("remoteId"),"updatedAt",n.getDouble("remoteAt")));
            ref=(JSONObject)Wire.send(remote,"ai.edit",edits,stop);
        }else{
            JSONObject doc=pick(n,TEXT);
            if(req.optBoolean("transcript"))merge(doc,pick(n,"segments"));
            if(req.optBoolean("personal"))merge(doc,pick(n,"memo chat"));
            JSONArray source=n.optJSONArray("frames");
            JSONArray captions=new JSONArray();
            if(source!=null)for(int i=0;i<source.length();i++)
                captions.put(pick(source.getJSONObject(i),"start caption"));
            put(doc,"frames",captions);
            ref=(JSONObject)Wire.send(remote,"ai.import",doc,stop);
        }
        return app.notes.associate(key,version,peer,ref);
    }
}
