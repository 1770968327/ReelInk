package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.app.Instrumentation;
import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import org.json.*;

/** Instrumentation is linked only into the non-distributable QA package. */
public final class Probe extends Instrumentation {
    Bundle args;
    @Override public void onCreate(Bundle args) { this.args=args;start(); }
    void report(String name, Object value) {
        Bundle info=new Bundle();
        info.putString("stream","\n"+name+" = "+value+"\n");
        sendStatus(1,info);
        Log.i("InkTest",name+" = "+value);
    }
    @Override public void onStart() {
        Bundle result=new Bundle();
        try {
            runOnMainSync(()->{});
            Ink ink=(Ink)getTargetContext().getApplicationContext();
            String test=args.getString("test","download");
            if ("download".equals(test)) download(ink);
            else if ("renderer".equals(test)) new CheckRenderer(this).run(ink);
            else if (oneOf(test,"ai","media","vision","speech","link","silent")) {
                try(CheckAI suite=new CheckAI(this)) { suite.run(ink,test); }
            }
            else if ("storage".equals(test)) storage(ink);
            else if ("cache".equals(test)) CheckCache.run(this,ink);
            else if ("publicVideo".equals(test)) publicVideo(ink);
            else if ("remoteWeb".equals(test)) new CheckPC(this,ink).runWeb();
            else if ("remoteAI".equals(test)) new CheckPC(this,ink).runAI();
            else if ("remote".equals(test)) new CheckPC(this,ink).run();
            else throw new IllegalArgumentException("Unknown test");
            result.putString("stream","\nPASS "+test+"\n");
            finish(Activity.RESULT_OK,result);
        } catch(Throwable e) {
            Log.e("InkTest","failure",e);
            result.putString("stream","\nFAIL "+Log.getStackTraceString(e));
            finish(Activity.RESULT_CANCELED,result);
        }
    }
    // Optional online test. Never use a user's links, tokens or cookies in this suite.
    static final String SAMPLE="https://developer.mozilla.org/shared-assets/videos/flower.mp4";
    void publicVideo(Ink app) throws Exception {
        if(app.vault.has("cookies"))throw new AssertionError("dedicated emulator only");
        JSONArray clips=(JSONArray)app.probe("inspect",obj("url",SAMPLE));
        JSONObject t=clips.getJSONObject(0);
        if(!SAMPLE.equals(t.getString("url")))throw new AssertionError("unexpected video");
        merge(t,obj("format","mp4","quality","best","cover",false,"subtitles",false));
        JSONArray keys=app.enqueue(new JSONArray().put(t)).getJSONArray("added");
        JSONObject row=waitFor(app,keys.getString(0));
        report("public video",pick(row,"status error duration total"));
        if(!"completed".equals(row.getString("status")) || row.getLong("total")<100000 ||
            Math.abs(row.getDouble("duration")-5.055)>0.12)throw new AssertionError("sample");
        app.media.view(row,0,false);
        app.remove(keys,true);
    }
    void storage(Ink app) throws Exception {
        java.util.Map<String,String> env=new java.util.HashMap<>();
        Engine.mediaProxy(env,android.net.ProxyInfo.buildDirectProxy("192.168.1.1",3128));
        if(!env.isEmpty())throw new AssertionError("nonlocal proxy");
        Engine.mediaProxy(env,android.net.ProxyInfo.buildDirectProxy("127.0.0.1",3128,
            java.util.Arrays.asList("*.example.org","example.com")));
        if(!"http://127.0.0.1:3128".equals(env.get("https_proxy")) ||
            !env.get("no_proxy").contains(".example.org"))throw new AssertionError("local proxy");
        String job=id();
        java.io.File folder=app.media.folder(job);
        Engine.mkdir(folder);
        JSONArray created=new JSONArray();
        try {
            java.io.File file=new java.io.File(folder,"同名笔记-"+job.substring(0,6)+".txt");
            java.nio.file.Files.write(file.toPath(),new byte[]{65});
            for(int i=0;i<2;i++){
                JSONArray result=app.media.publish(job,obj("path",file.getAbsolutePath()),new Engine.Stop());
                created.put(result.getJSONObject(0));
            }
            JSONObject a=created.getJSONObject(0), b=created.getJSONObject(1);
            if(a.getString("uri").equals(b.getString("uri")) || a.getString("name").equals(b.getString("name")))
                throw new AssertionError("duplicate display names");
            report("duplicate file",a.getString("name")+" / "+b.getString("name"));
        }finally{
            app.media.delete(created);
            Engine.remove(folder);
        }
    }
    void download(Ink app) throws Exception {
        JSONArray old=app.state().getJSONArray("items");
        for(int i=0;i<old.length();i++) {
            JSONObject row=old.getJSONObject(i);
            if ("http://media.example.org/ink.mp4".equals(row.optString("url")) &&
                oneOf(row.optString("status"),"failed","paused","cancelled"))
                app.remove(new JSONArray().put(row.getString("id")),false);
        }
        report("versions",app.probe("diagnostic",obj()));
        String url="http://media.example.org/ink.mp4";
        JSONArray links=(JSONArray)app.probe("links",obj("text","分享 "+url+" BV1xx411c7mD https://x.com/ink/status/12345678 https://v.douyin.com/ABCDEFG/ https://youtu.be/abcdefghijk"));
        report("links",links);
        if(links.length()!=5) throw new AssertionError(links);
        JSONArray clips=(JSONArray)app.probe("inspect",obj("url",url));
        report("clips",clips);
        JSONObject item=clips.getJSONObject(0);
        JSONArray items=new JSONArray();
        for(String format:new String[]{"mp4","mp3"}) {
            JSONObject t=copy(item);
            merge(t,obj("quality","best","format",format,"cover",false,"subtitles",false));
            items.put(t);
        }
        JSONArray keys=app.enqueue(items).getJSONArray("added");
        if (keys.length()!=2) throw new AssertionError(keys);
        String later=keys.getString(1);
        app.act(later,"pause");
        if(!"paused".equals(app.item(later).optString("status"))) throw new AssertionError("pause");
        app.act(later,"resume");
        for(int i=0;i<2;i++) {
            JSONObject row=waitFor(app,keys.getString(i));
            report("download",row);
            if(!"completed".equals(row.optString("status")) || row.getLong("total")<40) throw new AssertionError(row);
            app.media.view(row,0,false);
        }
        if(app.remove(keys,true)!=2) throw new AssertionError("delete");
        report("deleted",2);
    }
    JSONObject waitFor(Ink app,String key) throws Exception {
        for(int i=0;i<1600;i++) {
            JSONObject row=app.item(key);
            if (oneOf(row.optString("status"),"completed","cancelled","failed")) return row;
            Thread.sleep(400);
        }
        throw new AssertionError("timeout");
    }
}
