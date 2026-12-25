package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.function.Consumer;
import java.util.zip.*;
import javax.net.ssl.HttpsURLConnection;
import org.json.*;

/** User-initiated, hash-pinned model download or offline import. Never executable code. */
final class Speech {
    static final String MODEL="ggml-small-q5_1.bin", VAD="ggml-silero-v6.2.0.bin";
    private final Ink app;
    private final JSONObject info;
    private final File directory;
    Speech(Ink app) {
        this.app=app;
        directory=new File(app.getNoBackupFilesDir(),"speech");
        try(InputStream in=app.getAssets().open("models.json")){
            info=new JSONObject(new String(Engine.bytes(in,65536),StandardCharsets.UTF_8));
        }catch(Exception e){throw new IllegalStateException("缺少语音组件清单。");}
    }
    boolean ready() {
        return new File(directory,MODEL).length()==info.optJSONObject(MODEL).optLong("size")
            && new File(directory,VAD).length()==info.optJSONObject(VAD).optLong("size");
    }
    void remove() {
        Engine.remove(directory);
        if(directory.exists()) throw new IllegalStateException("模型仍在使用中。");
    }
    private static InputStream open(String address) throws Exception {
        URL url=new URL(address);
        for(int i=0;i<6;i++){
            if (!"https".equals(url.getProtocol()) || url.getUserInfo()!=null) break;
            HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(16000);
            c.setReadTimeout(45000);
            c.setRequestProperty("Accept-Encoding","identity");
            int status=c.getResponseCode();
            if(status==200) return c.getInputStream();
            String next=c.getHeaderField("Location");
            c.disconnect();
            if(status<300||status>399||next==null) break;
            url=new URL(url,next);
        }
        throw new IllegalStateException("模型下载失败，可改用离线组件包导入。");
    }
    private void receive(InputStream input,String name,Engine.Stop flag,Consumer<JSONObject> emit) throws Exception {
        JSONObject ref=info.getJSONObject(name);
        long size=ref.getLong("size");
        File target=new File(directory,name);
        File part=new File(directory,name+".part");
        MessageDigest hash=MessageDigest.getInstance("SHA-256");
        boolean ok=false;
        try {
            try (OutputStream out=new FileOutputStream(part)) {
                byte[] buf=new byte[131072];
                int previous=-1;
                long done=0;
                for(int n;(n=input.read(buf))!=-1;){
                    flag.check();
                    done+=n;
                    if(done>size) throw new IllegalArgumentException("模型大小不匹配，请选择 small-q5_1 文件。");
                    hash.update(buf,0,n);
                    out.write(buf,0,n);
                    int progress=(int)(done*99/size);
                    if(progress!=previous && MODEL.equals(name)) {
                        previous=progress;
                        emit.accept(obj("stage","正在安装转写模型","progress",progress,"total",size,"downloaded",done));
                    }
                }
                if(done!=size) throw new IllegalArgumentException("模型文件不完整。");
            }
            StringBuilder sha=new StringBuilder();
            for(byte value:hash.digest()) sha.append(String.format(Locale.ROOT,"%02x",value&255));
            if(!ref.getString("sha256").contentEquals(sha)) throw new IllegalArgumentException("文件校验未通过，请重新下载模型。");
            flag.check();
            if(!part.renameTo(target)) throw new IOException("model");
            ok=true;
        } finally {if(!ok)part.delete();}
    }
    void install(JSONObject source,Engine.Stop flag,Consumer<JSONObject> emit) throws Exception {
        Engine.mkdir(directory);
        try(InputStream vad=app.getAssets().open(VAD)){receive(vad,VAD,flag,emit);}
        try(InputStream data=source==null?open(info.getJSONObject(MODEL).getString("url")):app.sources.stream(source,0)){
            flag.setStream(data);
            if(source!=null && "zip".equals(Media.extension(source.optString("name")))){
                try(ZipInputStream zip=new ZipInputStream(new BufferedInputStream(data,131072))){
                    long budget=600L*1024*1024;
                    byte[] buffer=new byte[65536];
                    for(int count=0;count<120;count++){
                        ZipEntry file=zip.getNextEntry();
                        if(file==null)break;
                        if(file.getName().equals("offline/"+MODEL)||file.getName().equals(MODEL)) {
                            receive(zip,MODEL,flag,emit);
                            return;
                        }
                        for(int n;(n=zip.read(buffer))!=-1;) {
                            flag.check();
                            if((budget-=n)<0)throw new IllegalArgumentException("压缩包内容过大。");
                        }
                    }
                }
                throw new IllegalArgumentException("组件包内找不到 Whisper small-q5_1 模型。");
            }
            receive(data,MODEL,flag,emit);
        } finally {flag.setStream(null);}
    }
}
