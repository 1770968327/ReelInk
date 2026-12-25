package app.reelink.mobile;

import static app.reelink.mobile.Json.*;
import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.json.*;

/** An offline, app-owned origin. No website, network frame or file can use the bridge. */
public final class MainActivity extends Activity {
    private static final String ORIGIN="https://appassets.androidplatform.net/";
    private static final int COOKIES=41, INPUTS=42, SUBTITLE=43, MODEL=44, SCAN=45, QR_FILE=46;
    private Ink app;
    private WebView web;
    private FrameLayout container;
    private View status;
    private boolean ready=false;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Runnable loading=()->{
        if (web!=null && !ready) panel("正在打开影墨",null,false);
    };
    private final Runnable stalled=()->{
        if (web!=null && !ready) panel("界面加载较慢","可以继续等待，或重新加载影墨。",true);
    };
    private String incoming="", picker="";
    private int picking;
    private String theme="mist";

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        app=(Ink)getApplication();
        container=new FrameLayout(this);
        setContentView(container);
        if (Build.VERSION.SDK_INT>=30) {
            getWindow().setDecorFitsSystemWindows(false);
            container.setOnApplyWindowInsetsListener((view,insets)->{
                android.graphics.Insets i=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout()|WindowInsets.Type.ime());
                view.setPadding(i.left,i.top,i.right,i.bottom);
                return insets;
            });
            container.requestApplyInsets();
        }
        tint(app.state().optJSONObject("settings").optString("theme","mist"));
        receive(getIntent());
        try {
            openInterface();
        } catch (RuntimeException unavailable) {
            releaseWebView();
            panel("无法打开系统 WebView","请启用或更新 Android System WebView 后重试。",true);
        }
    }
    private void openInterface() {
        web=new WebView(this);
        web.setBackgroundColor("graphite".equals(theme)?0xff14171d:0xfff6f8fd);
        container.addView(web,new FrameLayout.LayoutParams(-1,-1));
        WebSettings settings=web.getSettings();
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(false);
        settings.setGeolocationEnabled(false);
        settings.setSaveFormData(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setTextZoom(100);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setVerticalScrollBarEnabled(false);
        CookieManager.getInstance().setAcceptCookie(false);
        WebView.setWebContentsDebuggingEnabled(BuildInfo.QA);
        web.setWebViewClient(new Assets());
        web.addJavascriptInterface(new Bridge(),"ReelInk");
        ui.postDelayed(loading,600);
        ui.postDelayed(stalled,30000);
        web.loadUrl(ORIGIN+"index.html");
    }
    private void dismissPanel() {
        ui.removeCallbacks(loading);
        ui.removeCallbacks(stalled);
        if(status!=null) container.removeView(status);
        status=null;
    }
    private void panel(String title,String detail,boolean retry) {
        if(isFinishing() || isDestroyed())return;
        if(status!=null)container.removeView(status);
        status=new StartupPanel(this, "graphite".equals(theme),title,detail,retry?this::reload:null);
        container.addView(status,new FrameLayout.LayoutParams(-1,-1));
    }
    private void reload() {
        // New Activity and bridge isolate replies from jobs submitted by the old page.
        if (incoming.isEmpty()) setIntent(new Intent(this,MainActivity.class));
        recreate();
    }
    private void releaseWebView() {
        dismissPanel();
        ready=false;
        WebView previous=web;
        web=null;
        if(previous==null)return;
        container.removeView(previous);
        previous.destroy();
    }
    private void tint(String value) {
        theme=value;
        boolean dark="graphite".equals(theme);
        int bg=Color.parseColor(dark?"#14171D":"#F6F8FD");
        container.setBackgroundColor(bg);
        if(web!=null)web.setBackgroundColor(bg);
        getWindow().setStatusBarColor(bg);
        getWindow().setNavigationBarColor(bg);
        if (Build.VERSION.SDK_INT>=30) {
            WindowInsetsController c=getWindow().getInsetsController();
            int lights=WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS|WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            if(c!=null)c.setSystemBarsAppearance(dark?0:lights,lights);
        } else getWindow().getDecorView().setSystemUiVisibility(dark?0:
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR|View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
    }
    private final class Assets extends WebViewClient {
        @Override public boolean onRenderProcessGone(WebView view,RenderProcessGoneDetail detail) {
            if(view!=web)return true;
            releaseWebView();
            picker="";
            panel("界面已中断", "重新加载即可查看已提交的任务。如反复出现，请更新系统 WebView。",true);
            return true;
        }
        @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req) {return true;}
        @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest req) {
            String url=req.getUrl().toString();
            if ("GET".equals(req.getMethod()) && url.startsWith(ORIGIN)) {
                String rel=url.substring(ORIGIN.length());
                if(rel.matches("index\\.html|assets/[A-Za-z0-9_.-]+\\.(css|js|png|svg|woff2)")) {
                    String type=switch (Media.extension(rel)) {
                        case "html" -> "text/html";
                        case "css" -> "text/css";
                        case "js" -> "application/javascript";
                        case "svg" -> "image/svg+xml";
                        case "woff2" -> "font/woff2";
                        default -> "image/png";
                    };
                    try {
                        return new WebResourceResponse(type,type.startsWith("text") || type.endsWith("javascript")?"UTF-8":null,
                            200,"OK",Collections.singletonMap("Cache-Control","no-store"),getAssets().open("ui/"+rel));
                    } catch(IOException ignored) {}
                }
            }
            return new WebResourceResponse("text/plain","UTF-8",404,"Not found",null,new ByteArrayInputStream(new byte[0]));
        }
    }
    @Override protected void onNewIntent(Intent i) {super.onNewIntent(i);setIntent(i);receive(i);}
    private void receive(Intent i) {
        if (i!=null && Intent.ACTION_SEND.equals(i.getAction()) && "text/plain".equals(i.getType())) {
            CharSequence text=i.getCharSequenceExtra(Intent.EXTRA_TEXT);
            if(text!=null) incoming=text.subSequence(0,Math.min(32000,text.length())).toString();
            deliver();
        }
    }
    private void deliver() {
        if (!ready || incoming.isEmpty()) return;
        event("share",incoming);
        incoming="";
    }
    @Override protected void onResume() {
        super.onResume();
        if(web!=null) web.onResume();
        if(ready) event("resume",null);
    }
    @Override protected void onPause() {
        if(web!=null) web.onPause();
        super.onPause();
    }
    @Override public void onBackPressed() {
        if (!ready) moveTaskToBack(true);
        else web.evaluateJavascript("Boolean(window.inkBack && window.inkBack())",reply->{
            if (!"true".equals(reply)) moveTaskToBack(true);
        });
    }
    @Override protected void onDestroy() {
        releaseWebView();
        super.onDestroy();
    }

    private void emit(JSONObject data) {
        runOnUiThread(()->{
            if (!isDestroyed() && !isFinishing() && web!=null) {
                String text=JSONObject.quote(data.toString()).replace("\u2028","\\u2028").replace("\u2029","\\u2029");
                web.evaluateJavascript("window.inkMessage && window.inkMessage(JSON.parse("+text+"))",null);
            }
        });
    }
    private void event(String name,Object data) {emit(obj("event",name,"data",data));}
    private void answer(String key,Object result) {emit(obj("id",key,"data",result));}
    private void fail(String key,Exception e) {
        if(BuildInfo.QA) android.util.Log.e("InkBridge","request",e);
        emit(obj("id",key,"error",error(e)));
    }
    private void notifications() {
        if (Build.VERSION.SDK_INT>=33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)!=PackageManager.PERMISSION_GRANTED &&
            !getSharedPreferences("settings",MODE_PRIVATE).getBoolean("asked",false)) {
            getSharedPreferences("settings",MODE_PRIVATE).edit().putBoolean("asked",true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS},74);
        }
    }
    private void pickFile(String key,int code) {
        if (!picker.isEmpty()) throw new IllegalStateException("已有文件选择窗口。");
        Intent choose=new Intent(Intent.ACTION_OPEN_DOCUMENT);
        choose.addCategory(Intent.CATEGORY_OPENABLE);
        choose.setType(code==QR_FILE?"image/*":"*/*");
        if(code==INPUTS)choose.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
        startActivityForResult(choose,code);
        picker=key;
        picking=code;
    }
    @Override protected void onActivityResult(int code,int status,Intent data) {
        super.onActivityResult(code,status,data);
        if (code!=picking || picker.isEmpty()) return;
        String key=picker;
        picker="";
        if(code==SCAN){
            if(data!=null&&data.hasExtra("error"))fail(key,new IllegalStateException(data.getStringExtra("error")));
            else answer(key,status==RESULT_OK&&data!=null?data.getStringExtra("invitation"):null);
            return;
        }
        if(status!=RESULT_OK || data==null || (data.getData()==null && data.getClipData()==null)) {answer(key,null);return;}
        Uri uri=data.getData();
        app.io.execute(()->{
            try {
                if(code==QR_FILE) {
                    if(uri==null || !"content".equals(uri.getScheme()))throw new IllegalArgumentException("请从相册选择配对二维码。");
                    answer(key,ScanActivity.image(this,uri));
                    return;
                }
                if(code!=COOKIES) {
                    JSONArray docs=new JSONArray();
                    if(data.getClipData()!=null && code==INPUTS) {
                        ClipData selection=data.getClipData();
                        if(selection.getItemCount()>20)throw new IllegalArgumentException("一次最多选择 20 个文件。");
                        for(int i=0;i<selection.getItemCount();i++)
                            docs.put(app.sources.grant(selection.getItemAt(i).getUri(),data.getFlags(),false));
                    } else {
                        if (uri==null) throw new IllegalArgumentException("请选择一个文件。");
                        docs.put(app.sources.grant(uri,data.getFlags(),code==MODEL));
                    }
                    answer(key,docs);
                    return;
                }
                if (!"content".equals(uri.getScheme())) throw new IllegalArgumentException("请选择本机文件。");
                if (code==COOKIES) {
                    try (InputStream stream=getContentResolver().openInputStream(uri)) {
                        if(stream==null) throw new IOException("file");
                        String text=new String(Engine.bytes(stream,1024*1024),StandardCharsets.UTF_8).replaceFirst("^\ufeff","");
                        if (!text.startsWith("# Netscape HTTP Cookie File") && !text.startsWith("# HTTP Cookie File"))
                            throw new IllegalArgumentException("请选择不超过 1 MB 的 Netscape Cookie 文本文件。");
                        app.vault.save("cookies",text);
                        answer(key,true);
                    }
                }
            } catch(Exception e) { fail(key,e); }
        });
    }
    private void foreground(String key,String action,JSONObject p) {
        if(web==null || isFinishing() || isDestroyed()) return;
        try {
            switch(action) {
                case "ready": dismissPanel();ready=true;answer(key,true);deliver();return;
                case "paste": {
                    ClipData clip=getSystemService(ClipboardManager.class).getPrimaryClip();
                    CharSequence text=clip!=null && clip.getItemCount()>0 ? clip.getItemAt(0).getText() : null;
                    if(text!=null && text.length()>(p.optBoolean("longText")?120000:32000))throw new IllegalArgumentException("内容过长，请分批粘贴。");
                    answer(key,text==null?"":text.toString());
                    return;
                }
                case "copy": getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("影墨",p.optString("text")));answer(key,true);return;
                case "pc.image": pickFile(key,QR_FILE);return;
                case "pc.scan": {
                    if(!picker.isEmpty())throw new IllegalStateException("已有扫码或文件选择窗口。");
                    picking=SCAN;
                    picker=key;
                    try{ startActivityForResult(new Intent(this,ScanActivity.class),SCAN); }
                    catch(Exception e){picker="";throw e;}
                    return;
                }
                case "pick": pickFile(key,INPUTS);return;
                case "pick.caption": pickFile(key,SUBTITLE);return;
                case "pick.model": pickFile(key,MODEL);return;
                case "cookies.pick": pickFile(key,COOKIES);return;
                case "view": case "share":
                    Intent intent=app.media.view(app.item(p.getString("id")),p.optInt("index",0),action.equals("share"));
                    try {startActivity(intent);}
                    catch(ActivityNotFoundException e){throw new IllegalStateException("没有可打开此文件的应用，请尝试分享。");}
                    answer(key,true);return;
                case "configure": if(p.has("theme")) tint(p.optString("theme"));break;
                case "add": case "create": notifications();break;
            }
            app.io.execute(()->{
                try { answer(key,background(action,p)); }
                catch(Exception e){fail(key,e);}
            });
        } catch(Exception e) {fail(key,e);}
    }
    private Object background(String action,JSONObject p) throws Exception {
        if(action.startsWith("pc."))return app.computer.route(action,p);
        switch(action) {
            case "state": return app.state();
            case "create": return app.create(p);
            case "speech.remove": app.removeModel();return true;
            case "ai.view": case "ai.clear": case "ai.save": case "ai.test": case "ai.models":
                return app.analysis.config(action,p);
            case "ai.ask": return app.analysis.ask(p);
            case "notes": return app.notes.list(p.optString("query",""));
            case "note": return app.notes.get(p.getString("id"));
            case "note.image": return app.notes.image(p.getString("id"),p.getString("file"));
            case "note.edit": return app.notes.edit(p);
            case "note.delete": app.deleteNote(p.getString("id"));return true;
            case "note.export": return app.notes.export(p.getString("id"),p.getString("text"),p.getString("format"));
            case "configure": return app.configure(p);
            case "diagnostic": case "links": case "inspect": return app.probe(action,p);
            case "stop": app.stopProbe(p.optString("key"));return true;
            case "cookies.clear": app.vault.save("cookies","");return true;
            case "add": return app.enqueue(p.getJSONArray("items"));
            case "action": app.act(p.getString("id"),p.getString("op"));return true;
            case "remove": return app.remove(p.getJSONArray("ids"),p.optBoolean("deleteFiles",false));
            case "pauseAll": app.pauseQueue(p.optString("kind","download"));return true;
            case "notice": {
                try(InputStream in=getAssets().open("licenses/Android.txt")){
                    return new String(Engine.bytes(in,100000),StandardCharsets.UTF_8);
                }
            }
            default: throw new IllegalArgumentException("当前版本不支持此操作。");
        }
    }
    private final class Bridge {
        @JavascriptInterface public void post(String text) {
            if (text==null || text.length()>2000000) return;
            try {
                JSONObject msg=new JSONObject(text);
                String key=msg.getString("id"), action=msg.getString("action");
                JSONObject data=msg.getJSONObject("data");
                if (!key.matches("[0-9]{1,12}")) return;
                runOnUiThread(()->foreground(key,action,data));
            } catch(JSONException ignored) {}
        }
    }
}
