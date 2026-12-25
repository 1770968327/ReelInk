package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Locale;
import javax.net.ssl.*;
import org.json.*;

/** One request per TLS connection. The QR pins the identity before any credential is sent. */
final class Wire implements AutoCloseable {
    private final SSLSocket socket;
    final DataInputStream in;
    final DataOutputStream out;
    private final Engine.Stop stop;
    static final long LIMIT=16L*1024*1024*1024;
    static final String CHANGED="电脑凭据不匹配或已失效。请在电脑上核对并重新配对。";
    static final String LOST="连接不到电脑，请检查网络、地址及电脑上的手机连接开关。";
    static final String INVALID="无法识别电脑返回的内容，请检查两端版本。";

    static String hex(byte[] data) {
        StringBuilder text=new StringBuilder();
        for (byte b:data) text.append(String.format(Locale.ROOT,"%02x",b&255));
        return text.toString();
    }
    static InetAddress address(String host) {
        if(!host.matches("(0|[1-9][0-9]{0,2})(\\.(0|[1-9][0-9]{0,2})){3}"))
            throw new IllegalArgumentException("请输入电脑的局域网 IPv4 地址。");
        String[] parts=host.split("\\.");
        byte[] raw=new byte[4];
        for(int i=0;i<4;i++){
            int n=Integer.parseInt(parts[i]);
            if(n>255)throw new IllegalArgumentException("网络地址无效。");
            raw[i]=(byte)n;
        }
        try {
            InetAddress result=InetAddress.getByAddress(raw);
            if(result.isSiteLocalAddress() || (raw[0]==100 && (raw[1]&0xc0)==0x40))return result;
        }catch(UnknownHostException ignored){}
        throw new IllegalArgumentException("仅支持局域网或专用网络的 IPv4 地址。");
    }
    static int port(int n){
        if(n<1024||n>65535)throw new IllegalArgumentException("端口范围为 1024 至 65535。");
        return n;
    }
    static JSONObject invitation(String text) {
        String[] field=text.trim().split("\\|",-1);
        if(field.length!=5 || !field[0].equals("reelink1") || !field[2].matches("[0-9]{4,5}") ||
                !field[3].matches("[a-f0-9]{64}") || !field[4].matches("[a-f0-9]{32}"))
            throw new IllegalArgumentException("请扫描轻存桌面端的配对二维码，或粘贴完整配对码。");
        address(field[1]);
        return obj("host",field[1],"port",port(Integer.parseInt(field[2])),"pin",field[3],"ticket",field[4]);
    }
    private static final class Identity implements X509TrustManager {
        private final byte[] digest;
        Identity(String pin){digest=pin.getBytes(StandardCharsets.US_ASCII);}
        @Override public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
        @Override public void checkClientTrusted(X509Certificate[] chain,String kind)throws CertificateException{
            throw new CertificateException("client");
        }
        @Override public void checkServerTrusted(X509Certificate[] chain,String kind)throws CertificateException{
            if(chain==null||chain.length!=1) throw new CertificateException("leaf");
            X509Certificate leaf=chain[0];
            leaf.checkValidity();
            try {
                byte[] der=MessageDigest.getInstance("SHA-256").digest(leaf.getEncoded());
                if(!MessageDigest.isEqual(digest,hex(der).getBytes(StandardCharsets.US_ASCII)))
                    throw new CertificateException("identity");
            }catch(NoSuchAlgorithmException e){throw new CertificateException(e);}
        }
    }
    Wire(JSONObject peer,String action,JSONObject p,Engine.Stop flag)throws Exception {
        stop=flag;
        Socket transport=new Socket();
        boolean established=false;
        try{
            stop.setStream(transport);
            stop.check();
            transport.connect(new InetSocketAddress(address(peer.getString("host")),port(peer.getInt("port"))),6500);
            transport.setTcpNoDelay(true);
            transport.setSoTimeout(11500);
            SSLContext context=SSLContext.getInstance("TLS");
            context.init(null,new TrustManager[]{new Identity(peer.getString("pin"))},null);
            socket=(SSLSocket)context.getSocketFactory().createSocket(transport,"reelink.local",transport.getPort(),true);
            socket.setEnabledProtocols(new String[]{"TLSv1.3","TLSv1.2"});
            socket.setSoTimeout(11500);
            socket.startHandshake();
            stop.check();
            socket.setSoTimeout("inspect".equals(action)||action.startsWith("ai.")?210000:
                oneOf(action,"push","pull")?50000:18000);
            in=new DataInputStream(new BufferedInputStream(socket.getInputStream(),65536));
            out=new DataOutputStream(new BufferedOutputStream(socket.getOutputStream(),65536));
            byte[] bytes=obj("v",1,"key",peer.getString("key"),"action",action,"data",p).toString().getBytes(StandardCharsets.UTF_8);
            if(bytes.length>1024*1024)throw new IllegalArgumentException("内容超过 1 MB，请分批处理。");
            out.writeInt(bytes.length);
            out.write(bytes);
            out.flush();
            established=true;
        }catch(SSLHandshakeException e){ throw new IllegalStateException(CHANGED,e); }
        catch(IOException e){throw new IllegalStateException(LOST,e);}
        finally{
            if(!established){try{transport.close();}catch(Exception ignored){} stop.setStream(null);}
        }
    }
    Object receive()throws Exception{
        try{
            stop.check();
            int size=in.readInt();
            if(size<2||size>16*1024*1024)throw new IllegalArgumentException(INVALID);
            byte[] data=new byte[size];in.readFully(data);stop.check();
            JSONObject body=new JSONObject(new String(data,StandardCharsets.UTF_8));
            if(!body.optBoolean("ok")){
                if("auth".equals(body.optString("code")))throw new Unpaired();
                throw new IllegalStateException(body.optString("error",INVALID));
            }
            return body.get("data");
        }catch(JSONException e){throw new IllegalStateException(INVALID,e);}
        catch(SocketTimeoutException e){throw new IllegalStateException("电脑响应超时，请先检查电脑上的处理进度。",e);}
        catch(IOException e){throw new IllegalStateException("与电脑的连接中断，请检查任务状态后重试。",e);}
    }
    static final class Unpaired extends IllegalStateException {
        Unpaired(){super("电脑未授权这台手机或已解除配对，请重新扫码。");}
    }
    static Object send(JSONObject peer,String action,JSONObject data,Engine.Stop stop)throws Exception {
        try(Wire channel=new Wire(peer,action,data,stop)){return channel.receive();}
    }
    @Override public void close() {
        try{socket.close();}catch(IOException ignored){}
        stop.setStream(null);
    }
}
