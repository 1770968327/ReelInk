package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.app.Application;
import android.content.*;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.os.SystemClock;
import android.util.Log;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import org.json.*;

/** Owns durable jobs, independent of WebView navigation and activity lifetime. */
public final class Ink extends Application {
    static final String SELECTION="format quality subtitles cover playlist";
    static final String CLIP="title author duration videoId url index platform watermark";
    static final String STATS="title author stage progress speed eta downloaded total actualQuality duration warning";
    private static final String TABLE="jobs";
    final ExecutorService io=Executors.newFixedThreadPool(4);
    final ExecutorService worker=Executors.newSingleThreadExecutor();
    private final LinkedHashMap<String,JSONObject> all=new LinkedHashMap<>();
    private final ConcurrentHashMap<String,Engine.Stop> probes=new ConcurrentHashMap<>();
    private SQLiteDatabase db;
    private SharedPreferences prefs;
    private String current="";
    private Engine.Stop active;
    private long lastUpdate;
    Engine engine;
    Media media;
    Vault vault;
    Sources sources;
    Notebook notes;
    Analysis analysis;
    Speech speech;
    Computer computer;

    @Override public void onCreate() {
        super.onCreate();
        engine=new Engine(this);
        media=new Media(this);
        vault=new Vault(this);
        prefs=getSharedPreferences("settings",MODE_PRIVATE);
        db=openOrCreateDatabase("reelink.db",MODE_PRIVATE,null);
        db.enableWriteAheadLogging();
        notes=new Notebook(this,db);
        sources=new Sources(this);
        speech=new Speech(this);
        computer=new Computer(this);
        analysis=new Analysis(this);
        try (Cursor secure=db.rawQuery("PRAGMA secure_delete=ON",null)) { secure.moveToFirst(); }
        db.execSQL("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, content TEXT NOT NULL)");
        try (Cursor rows=db.rawQuery("SELECT id,content FROM jobs ORDER BY rowid",null)) {
            while (rows.moveToNext()) {
                try { all.put(rows.getString(0), new JSONObject(rows.getString(1))); }
                catch(JSONException ignored) {}
            }
        }
        for(JSONObject t:all.values()) if (oneOf(t.optString("status"),"running","queued"))
            mark(t,"paused","已中断，点继续恢复");
        Set<String> retained=new HashSet<>();
        for(JSONObject t:all.values()) for(String key:new String[]{"source","caption"}) {
            JSONObject source=t.optJSONObject(key);
            if(source!=null) retained.add(source.optString("ref"));
        }
        io.execute(()->{
            sources.cleanup(retained);
            try { engine.prepare(); }
            catch(Exception e) { if (BuildInfo.QA) Log.e("InkWorker","prepare",e); }
        });
    }
    private void persist(JSONObject t) {
        String key=t.optString("id");
        put(t,"updatedAt",now());
        if (all.containsKey(key))
            db.execSQL("UPDATE jobs SET content=? WHERE id=?",new Object[]{t.toString(),key});
        else db.execSQL("INSERT INTO jobs VALUES(?,?)",new Object[]{key,t.toString()});
        all.put(key,t);
    }
    private void mark(JSONObject t,String status,String stage) {
        if ("completed".equals(status)) {
            t.remove("source");
            t.remove("caption");
            t.remove("revision");
        }
        put(t,"status",status);
        put(t,"stage",stage);
        put(t,"speed",0);
        put(t,"eta",null);
        if (!"failed".equals(status)) put(t,"error","");
        persist(t);
        // Publish a terminal status and release the worker slot under one lock.
        // A caller that already sees completion can remove this row immediately.
        if (oneOf(status,"completed","failed") && current.equals(t.optString("id"))) releaseSlot(t);
    }

    private void releaseSlot(JSONObject row) {
        String key=current;
        current="";
        active=null;
        if (row==null || oneOf(row.optString("status"),"completed","cancelled") ||
                !"download".equals(row.optString("kind"))) Engine.remove(media.folder(key));
    }
    synchronized JSONObject item(String key) {
        JSONObject t=all.get(key);
        if(t==null) throw new IllegalArgumentException("任务已移除。");
        return copy(t);
    }
    private synchronized JSONObject settings() {
        try { return new JSONObject(prefs.getString("choices","{}")); }
        catch(JSONException e) { return new JSONObject(); }
    }
    synchronized JSONObject configure(JSONObject p) {
        JSONObject next=settings();
        merge(next,pick(p,SELECTION+" theme font"));
        prefs.edit().putString("choices",next.toString()).apply();
        return next;
    }
    synchronized JSONObject state() {
        List<JSONObject> jobs=new ArrayList<>();
        for(JSONObject t:all.values()) {
            JSONObject row=copy(t);
            for(String privateField:new String[]{"outputs","revision","source","caption","computer"}) row.remove(privateField);
            JSONArray files=t.optJSONArray("outputs");
            if (files!=null) {
                JSONArray visible=new JSONArray();
                for(int i=0;i<files.length();i++) visible.put(pick(files.optJSONObject(i),"name type size location"));
                put(row,"files",visible);
            }
            jobs.add(row);
        }
        Collections.reverse(jobs);
        return obj("items",new JSONArray(jobs),"settings",settings(),"cookies",vault.has("cookies"),"build",engine.version(),"localReady",speech.ready());
    }
    private void validate(JSONObject t) {
        String url=t.optString("url","");
        if (!url.matches("https?://[^\\s]+") || url.length()>8192 ||
            !oneOf(t.optString("format"),"mp4","mp3","srt","cover") ||
            !oneOf(t.optString("quality"),"best","2160","1440","1080","720","480","360"))
            throw new IllegalArgumentException("请重新解析后选择格式与画质。");
    }
    private String signature(JSONObject t) {
        return pick(t,"url index format quality cover subtitles").toString();
    }
    synchronized JSONObject enqueue(JSONArray items) throws Exception {
        if (items.length()<1 || items.length()>100) throw new IllegalArgumentException("一次请选择 1 至 100 项。");
        Set<String> known=new HashSet<>();
        for (JSONObject t:all.values()) if (oneOf(t.optString("status"),"queued","running","paused"))
            known.add(signature(t));
        List<JSONObject> plan=new ArrayList<>();
        JSONArray ids=new JSONArray();
        for(int i=0;i<items.length();i++) {
            JSONObject row=pick(items.getJSONObject(i),CLIP+" "+SELECTION);
            validate(row);
            if (!known.add(signature(row))) continue;
            String key=id();
            ids.put(key);
            merge(row,obj("id",key,"kind","download","createdAt",now(),"progress",0,"downloaded",0,"total",0));
            plan.add(row);
        }
        for(JSONObject row:plan) mark(row,"queued","排队中");
        if (!plan.isEmpty()) startQueue();
        return obj("added",ids,"duplicates",items.length()-plan.size());
    }
    synchronized boolean transferring(){
        return all.values().stream().anyMatch(t->oneOf(t.optString("kind"),"push","pull")&&oneOf(t.optString("status"),"queued","running"));
    }
    synchronized JSONObject create(JSONObject p) throws Exception {
        String kind=p.getString("kind");
        if(!oneOf(kind,"model","summary","convert","push","pull"))throw new IllegalArgumentException("不支持的任务类型。");
        boolean model="model".equals(kind);
        if(model && (speech.ready()||all.values().stream().anyMatch(t->"model".equals(t.optString("kind"))&&oneOf(t.optString("status"),"queued","running"))))
            throw new IllegalStateException("转写组件已经安装或正在安装。");
        if("summary".equals(kind) && p.has("text")) put(p,"sources",new JSONArray().put(sources.pasted(p.getString("text"))));
        JSONArray inputs=p.optJSONArray("sources");
        if(inputs==null && model) inputs=new JSONArray().put(obj());
        if(inputs==null || inputs.length()<1 || inputs.length()>20) throw new IllegalArgumentException("请选择 1 至 20 个本机素材。");
        List<JSONObject> plan=new ArrayList<>();
        JSONArray keys=new JSONArray();
        for(int i=0;i<inputs.length();i++) {
            JSONObject request=inputs.getJSONObject(i);
            if(oneOf(kind,"push","pull")){
                JSONObject transfer=computer.plan(kind,request);
                plan.add(transfer);keys.put(transfer.getString("id"));
                continue;
            }
            JSONObject source;
            if("summary".equals(kind) && request.has("link")){
                String link=request.getString("link");
                if (link.length()>8192||!link.matches("https?://[^\\s]+"))throw new IllegalArgumentException("视频链接无效。");
                source=obj("link",link,"name","链接素材.mp4");
            }else source=model && !request.has("ref")?null:sources.describe(request);
            String title=source==null?"Whisper · 本机语音转写":source.getString("name");
            String format=model?"model":"summary".equals(kind)?"note":p.optString("format");
            if ("convert".equals(kind)&&!oneOf(format,"mp3","mp4","srt","cover")) throw new IllegalArgumentException("请选择转换格式。");
            String key=id();
            JSONObject row=obj("id",key,"kind",kind,"platform","local","title",title,"format",format,"createdAt",now(),
                "progress",0,"downloaded",0,"total",0,"quality","best","author","");
            if(source!=null) put(row,"source",source);
            if("summary".equals(kind)) merge(row,analysis.planned(p,source));
            plan.add(row);keys.put(key);
        }
        for(JSONObject t:plan)mark(t,"queued","排队中");
        startQueue();
        return obj("added",keys);
    }
    synchronized void deleteNote(String key) throws Exception {
        notes.delete(key);
        JSONObject row=all.get(key);
        if(row!=null && "summary".equals(row.optString("kind")) && key.equals(row.optString("noteId"))){
            db.delete(TABLE,"id=?",new String[]{key});
            all.remove(key);
        }
    }
    synchronized void removeModel() {
        for(JSONObject row:all.values()) if(oneOf(row.optString("kind"),"model","summary") &&
            oneOf(row.optString("status"),"queued","running"))throw new IllegalStateException("请等待转写相关任务结束。");
        speech.remove();
    }
    private void startQueue() {
        try { startForegroundService(new Intent(this, Jobs.class)); }
        catch (RuntimeException e) {
            for(JSONObject t:all.values()) if ("queued".equals(t.optString("status"))) mark(t,"paused","请回到应用后继续");
            throw new IllegalStateException("请回到影墨窗口后再继续任务。");
        }
    }
    synchronized void act(String key, String op) {
        JSONObject t=item(key);
        String status=t.optString("status");
        boolean running=key.equals(current);
        if (oneOf(op,"resume","retry") && oneOf(status,"paused","failed","cancelled")) {
            mark(t,"queued","排队中");
            startQueue();
        } else if ("pause".equals(op) && oneOf(status,"running","queued")) {
            mark(t,"paused","已暂停");
            if (running) active.stop();
        } else if ("cancel".equals(op) && oneOf(status,"running","queued","paused")) {
            mark(t,"cancelled","已取消");
            if (running) active.stop();
            else Engine.remove(media.folder(key));
        } else throw new IllegalArgumentException("任务状态已变化，请刷新后重试。");
    }
    synchronized void pauseQueue(String kind) {
        for(JSONObject t:all.values()) if ((kind.isEmpty()||kind.equals(t.optString("kind"))) && oneOf(t.optString("status"),"running","queued")) {
            mark(t,"paused","已暂停");
            if (active!=null && current.equals(t.optString("id"))) active.stop();
        }
    }
    synchronized int remove(JSONArray ids, boolean files) throws Exception {
        int n=0;
        Set<String> chosen=new LinkedHashSet<>();
        for(int i=0;i<ids.length();i++) {
            String key=ids.getString(i);
            JSONObject row=item(key);
            if (key.equals(current) || oneOf(row.optString("status"),"running","queued"))
                throw new IllegalStateException("请先暂停或取消正在处理的任务。");
            chosen.add(key);
        }
        for(JSONObject t:all.values()) {
            JSONObject source=t.optJSONObject("source");
            if(source!=null && chosen.contains(source.optString("taskId")) &&
                oneOf(t.optString("status"),"queued","running","paused") && !chosen.contains(t.optString("id")))
                throw new IllegalStateException("所选成品仍在被其他任务使用。");
        }
        for (String key:chosen) {
            JSONObject t=all.get(key);
            if (files && !media.delete(t.optJSONArray("outputs")))
                throw new IllegalStateException("部分文件无法删除，已保留对应记录。");
            Engine.remove(media.folder(key));
            db.delete(TABLE,"id=?",new String[]{key});
            all.remove(key);
            n++;
        }
        return n;
    }
    JSONObject cookies(JSONObject data) throws Exception {
        if (vault.has("cookies")) put(data,"cookies",vault.read("cookies"));
        return data;
    }
    Object probe(String action, JSONObject payload) throws Exception {
        String key=payload.optString("key",id());
        if (!key.matches("[a-zA-Z0-9_-]{1,80}")) throw new IllegalArgumentException("解析编号无效。");
        Engine.Stop stop=new Engine.Stop();
        if (probes.size()>=3 || probes.putIfAbsent(key,stop)!=null) throw new IllegalStateException("正在解析其他链接，请稍后再试。");
        File dir=new File(getCacheDir(),"probe-"+id());
        try {
            JSONObject p=pick(payload,"text url playlist");
            if ("inspect".equals(action)) cookies(p);
            return engine.run(action,p,dir,stop,a->{});
        } finally { probes.remove(key); Engine.remove(dir); }
    }
    void stopProbe(String key) {
        Engine.Stop s=probes.get(key);
        if (s!=null) s.stop();
    }
    private synchronized JSONObject claim() {
        if (!current.isEmpty()) return null;
        for(JSONObject t:all.values()) if ("queued".equals(t.optString("status"))) {
            current=t.optString("id");
            active=new Engine.Stop();
            lastUpdate=0;
            mark(t,"running","准备中");
            return copy(t);
        }
        return null;
    }
    private synchronized void report(JSONObject stats,Consumer<JSONObject> notify) {
        if (active==null || active.stopped) return;
        JSONObject row=all.get(current);
        long time=SystemClock.elapsedRealtime();
        if (time-lastUpdate<460 && row.optString("stage").equals(stats.optString("stage"))) return;
        lastUpdate=time;
        merge(row,pick(stats,STATS));
        put(row,"progress",Math.min(99,Math.max(0,row.optDouble("progress",0))));
        persist(row);
        notify.accept(copy(row));
    }
    boolean next(Consumer<JSONObject> notify) {
        JSONObject t=claim();
        if (t==null) return false;
        String key=t.optString("id");
        Engine.Stop stop=active;
        File folder=media.folder(key);
        try {
            notify.accept(t);
            String kind=t.optString("kind");
            Engine.mkdir(folder);
            Consumer<JSONObject> progress=stats->report(stats,notify);
            if ("summary".equals(kind)) {
                JSONObject note=analysis.run(t,folder,stop,progress);
                synchronized(this) {
                    if (!stop.stopped) {
                        notes.save(note,folder);
                        JSONObject row=all.get(key);
                        merge(row,pick(note,"title warning duration model"));
                        put(row,"noteId",key);
                        put(row,"progress",100);
                        mark(row,"completed","已生成笔记");
                    }
                }
                return true;
            }
            if ("model".equals(kind)) {
                speech.install(t.optJSONObject("source"),stop,progress);
                synchronized(this) {
                    if(!stop.stopped) {
                        JSONObject row=all.get(key);
                        put(row,"progress",100);
                        mark(row,"completed","已安装");
                    }
                }
                return true;
            }
            JSONObject result;
            if(oneOf(kind,"push","pull")){
                result=computer.transfer(t,folder,stop,progress);
                if("push".equals(kind)) {
                    synchronized(this){
                        if(!stop.stopped) {
                            JSONObject row=all.get(key);
                            merge(row,pick(result,"receipt title"));
                            put(row,"progress",100);
                            mark(row,"completed","已发送");
                        }
                    }
                    return true;
                }
            } else if ("convert".equals(kind)) {
                JSONObject input=sources.local(t.getJSONObject("source"),folder,stop,false);
                merge(input,pick(t,"id format"));
                result=(JSONObject)engine.run("convert",input,folder,stop,progress);
            } else {
                result=(JSONObject)engine.run("download",cookies(obj("item",t)),folder,stop,progress);
            }
            stop.check();
            report(obj("stage","保存到手机","progress",99),notify);
            JSONArray files=media.publish(key,result,stop);
            synchronized(this) {
                if (stop.stopped) {
                    media.delete(files);
                } else {
                    JSONObject row=all.get(key);
                    merge(row,pick(result,"title author duration actualQuality warning"));
                    if ("pull".equals(kind)) put(row,"format",result.getString("format"));
                    long size=files.getJSONObject(0).getLong("size");
                    merge(row,obj("outputs",files,"total",size,"downloaded",size,"progress",100));
                    mark(row,"completed","已完成");
                }
            }
        } catch(Exception e) {
            if (BuildInfo.QA) Log.e("InkWorker","task",e);
            synchronized(this) {
                JSONObject row=all.get(key);
                if (row!=null && "running".equals(row.optString("status"))) {
                    put(row,"error",stop.stopped?"处理超时，请重试。":error(e));
                    mark(row,"failed","处理失败");
                }
            }
        } finally {
            synchronized(this) {
                if (current.equals(key)) releaseSlot(all.get(key));
            }
        }
        return true;
    }
}
