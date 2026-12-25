package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import java.io.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import org.json.*;

/** Endpoint-bound phone credentials. They are never part of a task, note, IPC reply or log. */
final class Analysis {
    private final Ink app;
    private final AtomicBoolean asking=new AtomicBoolean();
    private static final String FIELDS="baseUrl model kind speech speechModel visionModel";
    private static final String OPTIONS="mode vision style language";
    Analysis(Ink app) { this.app=app; }

    private JSONObject stored() throws Exception {
        String val=app.vault.read("api");
        if(val.isEmpty()) return obj("kind","chat","speech","off","speechModel","whisper-1","baseUrl","","visionModel","","model","");
        return new JSONObject(val);
    }
    JSONObject view() throws Exception {
        JSONObject old=stored();
        JSONObject safe=pick(old,FIELDS);
        put(safe,"hasKey",!old.optString("apiKey","").isEmpty());
        put(safe,"localReady",app.speech.ready());
        return safe;
    }
    private JSONObject draft(JSONObject in) throws Exception {
        JSONObject raw=pick(in,FIELDS);
        JSONObject old=stored();
        for(String key:FIELDS.split(" ")) {
            String val=raw.optString(key,old.optString(key,"")).trim();
            if(val.length()>(key.equals("baseUrl")?2048:256))throw new IllegalArgumentException("配置内容过长。");
            put(raw,key,val);
        }
        String secret=in.optString("apiKey","").trim();
        if(secret.isEmpty() && !in.optBoolean("clearKey") && old.optString("baseUrl").equals(raw.optString("baseUrl")))
            secret=old.optString("apiKey","");
        if(secret.length()>8192)throw new IllegalArgumentException("请检查 API 密钥。");
        put(raw,"apiKey",secret);
        return raw;
    }
    Object request(String action,JSONObject data) throws Exception {
        File work=new File(app.getCacheDir(),"api-"+id());
        try { return app.engine.run(action,data,work,new Engine.Stop(),s->{}); }
        finally { Engine.remove(work); }
    }
    Object config(String action, JSONObject input) throws Exception {
        if("ai.view".equals(action))return view();
        if("ai.clear".equals(action)){app.vault.save("api","");return view();}
        JSONObject cfg=draft(input);
        if("ai.save".equals(action)){
            JSONObject verified=(JSONObject)request("ai.validate",obj("profile",cfg));
            put(cfg,"baseUrl",verified.getString("baseUrl"));
            put(cfg,"revision",id());
            app.vault.save("api",cfg.toString());
            return view();
        }
        if(oneOf(action,"ai.models","ai.test")) return request(action,obj("profile",cfg));
        throw new IllegalArgumentException("未知的服务操作。");
    }
    JSONObject planned(JSONObject p,JSONObject src) throws Exception {
        JSONObject cfg=stored();
        if(!cfg.has("revision")) throw new IllegalArgumentException("请先在 AI 设置中保存文字服务。");
        JSONObject opts=pick(p.getJSONObject("options"),OPTIONS);
        String mode=opts.getString("mode");
        if(Sources.text(src.getString("name"))) {
            if(oneOf(mode,"speech","visual"))throw new IllegalArgumentException("文字材料请用字幕优先或仅使用字幕。");
            put(opts,"mode","subtitle");put(opts,"vision",false);
        }
        if("speech".equals(opts.optString("mode")) && "off".equals(cfg.optString("speech")))
            throw new IllegalArgumentException("请在 AI 设置中选择语音转写服务。");
        if("speech".equals(opts.optString("mode")) && "local".equals(cfg.optString("speech")) && !app.speech.ready())
            throw new IllegalArgumentException("请先在 AI 设置中安装本机转写模型。");
        JSONObject result=obj("revision",cfg.getString("revision"),"options",opts);
        if(p.optJSONObject("caption")!=null && !Sources.text(src.getString("name")) && oneOf(mode,"subtitle","auto"))
            put(result,"caption",app.sources.describe(p.getJSONObject("caption")));
        return result;
    }
    private JSONObject fromLink(JSONObject t,File work,Engine.Stop flag,Consumer<JSONObject> report,boolean captions) throws Exception {
        File source=new File(work,"source");
        Engine.mkdir(source);
        report.accept(obj("stage","解析链接","progress",1));
        JSONArray clips=(JSONArray)app.engine.run("inspect",app.cookies(obj("url",t.getJSONObject("source").getString("link"),"playlist",false)),source,flag,s->{});
        if (clips.length()!=1)throw new IllegalArgumentException("请使用单条视频链接，也可以下载后从历史选择。");
        JSONObject clip=clips.getJSONObject(0);
        merge(clip,obj("id",t.getString("id"),"format","mp4","quality","480","subtitles",captions,"cover",false));
        put(t,"title",clip.optString("title","链接素材"));
        JSONObject result=(JSONObject)app.engine.run("download",app.cookies(obj("item",clip)),source,flag,
            s->report.accept(obj("stage","获取视频素材","progress",Math.max(1,s.optDouble("progress",0)*0.3))));
        flag.check();
        JSONObject data=pick(result,"path");
        JSONArray extras=result.optJSONArray("extras");
        if(captions && extras!=null)for(int i=0;i<extras.length();i++) {
            if(Sources.text(extras.getString(i))){put(data,"subtitle",extras.getString(i));break;}
        }
        return data;
    }
    JSONObject run(JSONObject t,File work,Engine.Stop flag,Consumer<JSONObject> report) throws Exception {
        JSONObject cfg=stored();
        if(!t.optString("revision").equals(cfg.optString("revision")))
            throw new IllegalStateException("AI 设置已更改，请重新选择素材并确认使用新的服务。");
        JSONObject options=t.getJSONObject("options");
        boolean subtitle=oneOf(options.optString("mode"),"subtitle","auto");
        boolean linked=t.getJSONObject("source").has("link");
        JSONObject data=linked?fromLink(t,work,flag,report,subtitle):
            app.sources.local(t.getJSONObject("source"),work,flag,subtitle&&!t.has("caption"));
        if(!t.optString("revision").equals(stored().optString("revision")))
            throw new IllegalStateException("AI 设置已更改，请重新提交。");
        if(t.has("caption")) put(data,"subtitle",app.sources.subtitle(t.getJSONObject("caption"),work,flag).toString());
        put(data,"profile",cfg);
        put(data,"options",options);
        JSONObject result=(JSONObject)app.engine.run("ai.run",data,work,flag,s->{
            if(linked)put(s,"progress",30+s.optDouble("progress",0)*0.7);
            report.accept(s);
        });
        flag.check();
        put(result,"sourceTitle",t.optString("title"));
        put(result,"id",t.getString("id"));
        put(result,"origin","phone");
        merge(result,pick(options,"style language"));
        return result;
    }
    JSONObject ask(JSONObject p) throws Exception {
        if(!asking.compareAndSet(false,true)) throw new IllegalStateException("请等待上一条回答。");
        try {
            JSONObject cfg=stored();
            if(!cfg.has("revision")) throw new IllegalArgumentException("请先在 AI 设置中添加文字服务。");
            String key=p.getString("id"),question=p.getString("question").trim();
            if(question.isEmpty()||question.length()>4000) throw new IllegalArgumentException("请输入 4000 字以内的问题。");
            JSONObject n=app.notes.get(key);
            JSONObject answer=(JSONObject)request("ai.ask",obj("profile",cfg,"note",n,"question",question));
            return app.notes.reply(key,question,answer);
        } finally { asking.set(false); }
    }
}
