package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.content.Context;
import android.net.ConnectivityManager;
import android.net.ProxyInfo;
import android.system.Os;
import android.system.OsConstants;
import android.util.Log;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.security.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import java.util.zip.*;
import org.json.*;

/** Single-operation children isolate media work. Their inputs never use a shell. */
final class Engine {
    static final class Stop {
        volatile boolean stopped;
        private volatile boolean expired;
        private void timeout() { expired=true; stop(); }
        private Process child;
        private int group;
        private Closeable stream;
        synchronized void attach(Process p) {
            child=p;
            if (stopped) stop();
        }
        synchronized void setStream(Closeable item) {
            stream=item;
            if (stopped) stop();
        }
        synchronized void group(int value) {
            if (child != null && value > 1 && child.isAlive()) group=value;
        }
        synchronized void clear() { child=null; stream=null; group=0; }
        synchronized void stop() {
            stopped=true;
            if (stream != null) try { stream.close(); } catch (Exception ignored) {}
            if (child != null && child.isAlive()) {
                if (group>1) try { Os.kill(-group, OsConstants.SIGKILL); } catch (Exception ignored) {}
                child.destroyForcibly();
            }
        }
        void check() { if (stopped) throw new IllegalStateException("操作已停止。"); }
    }

    private final Context ctx;
    private final File root, nativeDir;
    private final ScheduledExecutorService timer=Executors.newSingleThreadScheduledExecutor();
    private File runtime, code, bin;
    private final JSONObject info;

    Engine(Context context) {
        ctx=context;
        root=new File(ctx.getNoBackupFilesDir(), "engine");
        nativeDir=new File(ctx.getApplicationInfo().nativeLibraryDir);
        try (InputStream in=ctx.getAssets().open("catalog.json")) {
            info=new JSONObject(new String(bytes(in, 4096), StandardCharsets.UTF_8));
        } catch (Exception e) { throw new IllegalStateException("程序包不完整。", e); }
    }
    JSONObject version() { return pick(info, "version engine arch"); }

    static byte[] bytes(InputStream in, int max) throws IOException {
        ByteArrayOutputStream out=new ByteArrayOutputStream();
        byte[] b=new byte[16384];
        for (int n; (n=in.read(b))!=-1;) {
            if (out.size()+n>max) throw new IllegalArgumentException("文件过大。");
            out.write(b,0,n);
        }
        return out.toByteArray();
    }
    static void mkdir(File f) throws IOException {
        if (!f.isDirectory() && !f.mkdirs() && !f.isDirectory()) throw new IOException("mkdir");
    }
    static void remove(File f) {
        if (!Files.isSymbolicLink(f.toPath()) && f.isDirectory()) {
            File[] children=f.listFiles();
            if (children!=null) for (File child:children) remove(child);
        }
        f.delete();
    }
    private static File child(File dir, String name) throws IOException {
        File f=new File(dir,name);
        if (!f.getCanonicalPath().startsWith(dir.getCanonicalPath()+"/")) throw new IOException("invalid asset");
        return f;
    }
    // A hard power-off can persist the directory rename before all of the data.
    // Read expected lengths and symlinks from the signed APK, never from the cache.
    private boolean installed(String name,File folder) throws Exception {
        if (!folder.isDirectory() || Files.isSymbolicLink(folder.toPath())) return false;
        JSONObject expected;
        try (InputStream in=ctx.getAssets().open(name+".files.json")) {
            expected=new JSONObject(new String(bytes(in,1048576),StandardCharsets.UTF_8));
        }
        if (expected.length()==0) return false;
        try {
            for (Iterator<String> it=expected.keys();it.hasNext();) {
                String key=it.next(), path=new File(folder,key).getAbsolutePath();
                Object entry=expected.get(key);
                android.system.StructStat st=Os.lstat(path);
                if (entry instanceof Number length) {
                    if (!OsConstants.S_ISREG(st.st_mode) || (st.st_mode & 0222)!=0 ||
                            st.st_size!=length.longValue()) return false;
                } else if (!(entry instanceof String target) || !OsConstants.S_ISLNK(st.st_mode) ||
                        !target.equals(Os.readlink(path))) return false;
            }
            return true;
        } catch (android.system.ErrnoException missing) { return false; }
    }
    private File extract(String name) throws Exception {
        String sha=info.getString(name);
        File dest=new File(root, name+"-"+sha.substring(0,20));
        if (installed(name,dest)) return dest;
        // Only discard this archive's private extraction. Tasks and user files are elsewhere.
        if (dest.exists() || Files.isSymbolicLink(dest.toPath())) {
            if (BuildInfo.QA) Log.w("InkWorker","repairing "+name);
            remove(dest);
        }
        File temp=new File(root, ".setup-"+id());
        mkdir(temp);
        try {
            MessageDigest hash=MessageDigest.getInstance("SHA-256");
            try (InputStream input=ctx.getAssets().open(name+".zip");
                 DigestInputStream digest=new DigestInputStream(new BufferedInputStream(input, 131072), hash);
                 ZipInputStream zip=new ZipInputStream(digest)) {
                byte[] buffer=new byte[65536];
                for (ZipEntry e;(e=zip.getNextEntry())!=null;) {
                    if (e.isDirectory()) continue;
                    File target=child(temp,e.getName());
                    mkdir(target.getParentFile());
                    try (FileOutputStream out=new FileOutputStream(target)) {
                        for (int n; (n=zip.read(buffer))!=-1;) out.write(buffer,0,n);
                    }
                    if (!target.setReadOnly()) throw new IOException("readonly");
                }
                // ZipInputStream stops at the central directory.
                while (digest.read(buffer)!=-1) { }
            }
            StringBuilder actual=new StringBuilder();
            for (byte b:hash.digest()) actual.append(String.format(Locale.ROOT,"%02x",b & 255));
            if (!sha.contentEquals(actual)) throw new IllegalStateException("组件校验失败，请重新安装。");
            File links=new File(temp,"links.json");
            if (links.isFile()) {
                JSONObject pairs=new JSONObject(new String(Files.readAllBytes(links.toPath()),StandardCharsets.UTF_8));
                for (Iterator<String> it=pairs.keys();it.hasNext();) {
                    String path=it.next(), target=pairs.getString(path);
                    File f=child(temp,path);
                    if (!new File(f.getParentFile(),target).getCanonicalPath().startsWith(temp.getCanonicalPath()+"/"))
                        throw new IOException("target");
                    Os.symlink(target,f.getAbsolutePath());
                }
            }
            if (!installed(name,temp)) throw new IllegalStateException("组件解压不完整，请检查剩余空间后重试。");
            if (!temp.renameTo(dest)) throw new IOException("publish");
            return dest;
        } finally { if (temp.exists()) remove(temp); }
    }
    synchronized void prepare() throws Exception {
        if (bin!=null) return;
        mkdir(root);
        runtime=extract("runtime");
        code=extract("worker");
        File tools=new File(root,"tools");
        mkdir(tools);
        for (String tool:new String[]{"ffprobe","ffmpeg","qjs","whisper"}) {
            File target=new File(nativeDir,"lib"+tool+".so");
            if (!target.canExecute()) throw new IllegalStateException("未能加载媒体组件，请检查安装包架构。");
            File link=new File(tools,tool);
            Files.deleteIfExists(link.toPath());
            Os.symlink(target.getAbsolutePath(),link.getAbsolutePath());
        }
        File[] entries=root.listFiles();
        if (entries!=null) for (File f:entries)
            if (!f.equals(runtime) && !f.equals(code) && !f.equals(tools)) remove(f);
        bin=tools;
    }
    // Android's direct proxy preferences are not inherited by native processes.
    // Only use an explicitly configured on-device HTTP proxy for media requests.
    static void mediaProxy(Map<String,String> env, ProxyInfo proxy) {
        if (proxy==null || (proxy.getPacFileUrl()!=null && !proxy.getPacFileUrl().toString().isEmpty())) return;
        String host=proxy.getHost();
        if ("localhost".equalsIgnoreCase(host)) host="127.0.0.1";
        else if ("::1".equals(host)) host="[::1]";
        else if (!"127.0.0.1".equals(host) && !"[::1]".equals(host)) return;
        int port=proxy.getPort();
        if (port<1 || port>65535) return;
        List<String> skip=new ArrayList<>(Arrays.asList("localhost","127.0.0.1","::1","[::1]"));
        String[] exclusions=proxy.getExclusionList();
        if (exclusions!=null) for (String rule:exclusions) {
            String name=rule.trim();
            if (name.isEmpty()) continue;
            if (name.startsWith("*.")) name=name.substring(1);
            if (!name.matches("[a-zA-Z0-9_.:-]+")) return;
            skip.add(name);
        }
        String endpoint="http://"+host+":"+port;
        env.put("http_proxy",endpoint);
        env.put("https_proxy",endpoint);
        env.put("no_proxy",String.join(",",skip));
    }
    Object run(String action, JSONObject data, File cwd, Stop flag, Consumer<JSONObject> progress) throws Exception {
        flag.check();
        prepare();
        mkdir(cwd);
        flag.check();
        String home=new File(runtime,"py/usr").getAbsolutePath();
        File python=new File(nativeDir,"libpython.so");
        ProcessBuilder pb=new ProcessBuilder(python.toString(),"-B","-u",new File(code,"worker.py").toString());
        pb.directory(cwd);
        Map<String,String> env=pb.environment();
        if (oneOf(action,"inspect","download")) {
            try {
                ConnectivityManager net=ctx.getSystemService(ConnectivityManager.class);
                if (net!=null) mediaProxy(env,net.getDefaultProxy());
            } catch (SecurityException ignored) { /* The system may restrict proxy discovery. */ }
        }
        env.put("PYTHONHOME",home);
        env.put("PYTHONPATH",code.getAbsolutePath());
        env.put("LD_LIBRARY_PATH",home+"/lib:"+new File(runtime,"ff/usr/lib")+":"+nativeDir);
        env.put("SSL_CERT_FILE",home+"/etc/tls/cert.pem");
        env.put("PATH",bin+":/system/bin");
        env.put("HOME",ctx.getNoBackupFilesDir().getAbsolutePath());
        env.put("TMPDIR",cwd.getAbsolutePath());
        env.put("PYTHONUTF8","1");
        env.put("PYTHONNOUSERSITE","1");
        env.put("PYTHONIOENCODING","utf-8");
        env.put("REELINK_ANDROID_BIN",bin.getAbsolutePath());
        env.put("REELINK_SPEECH",new File(ctx.getNoBackupFilesDir(),"speech").getAbsolutePath());
        env.put("YTDLP_NO_PLUGINS","1");
        if (BuildInfo.QA) { env.put("REELINK_TEST","1");env.put("REELINK_TEST_ACTION",action); }
        Process p=pb.start();
        flag.attach(p);
        Thread errors=new Thread(()->{
            try (BufferedReader read=new BufferedReader(new InputStreamReader(p.getErrorStream(), StandardCharsets.UTF_8))) {
                for (String line; (line=read.readLine())!=null;)
                    if (BuildInfo.QA) Log.w("InkWorker",line);
            } catch (Exception ignored) {}
        },"ink-stderr");
        errors.start();
        boolean probe=oneOf(action,"links","diagnostic","inspect");
        ScheduledFuture<?> timeout=timer.schedule(flag::timeout,probe?160:19800,TimeUnit.SECONDS);
        try {
            try (OutputStream out=p.getOutputStream()) {
                out.write((obj("action",action,"data",data).toString()+"\n").getBytes(StandardCharsets.UTF_8));
            }
            try (BufferedReader reader=new BufferedReader(new InputStreamReader(p.getInputStream(),StandardCharsets.UTF_8))) {
                for (String line; (line=reader.readLine())!=null;) {
                    if (!line.startsWith("{")) continue;
                    JSONObject evt=new JSONObject(line);
                    switch (evt.optString("type")) {
                        case "group": flag.group(evt.optInt("data")); break;
                        case "progress": progress.accept(evt.getJSONObject("data")); break;
                        case "result": return evt.get("data");
                        case "error": throw new IllegalStateException(evt.getString("data"));
                    }
                }
            }
            flag.check();
            throw new IllegalStateException("媒体引擎意外退出，请到「我的」运行组件自检。");
        } catch (Exception e) {
            if (flag.expired) {
                String hint=switch (action) {
                    case "links" -> "识别链接超时。请减少一次粘贴的内容，或稍后重试。";
                    case "inspect" -> "视频解析超时。请检查网络后重试，合集可先关闭展开选项。";
                    case "diagnostic" -> "组件自检超时，请关闭其他任务再试。";
                    default -> "任务处理超时，请重试。";
                };
                throw new IllegalStateException(hint,e);
            }
            throw e;
        } finally {
            timeout.cancel(false);
            if (!p.waitFor(600,TimeUnit.MILLISECONDS)) p.destroyForcibly();
            flag.clear();
        }
    }
}
