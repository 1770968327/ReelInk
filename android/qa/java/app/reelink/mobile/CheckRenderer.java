package app.reelink.mobile;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.webkit.WebViewRenderProcess;
import android.widget.Button;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** Exercised only in the disposable QA app. No crash command is exposed to the page. */
final class CheckRenderer {
    private final Probe test;
    CheckRenderer(Probe test) { this.test=test; }
    private static <T extends View> T find(View view,Class<T> type) {
        if(type.isInstance(view))return type.cast(view);
        if(view instanceof ViewGroup parent)for(int i=0;i<parent.getChildCount();i++) {
            T result=find(parent.getChildAt(i),type);
            if(result!=null)return result;
        }
        return null;
    }
    private View content(Activity a) { return a.findViewById(android.R.id.content); }
    private void waitPage(Activity a) throws Exception {
        long until=android.os.SystemClock.elapsedRealtime()+150000;
        while(android.os.SystemClock.elapsedRealtime()<until) {
            CountDownLatch signal=new CountDownLatch(1);
            AtomicBoolean loaded=new AtomicBoolean();
            test.runOnMainSync(()->{
                WebView view=find(content(a),WebView.class);
                if(view==null) { signal.countDown();return; }
                view.evaluateJavascript("Boolean(window.inkMessage && document.querySelector('textarea'))",result->{
                    loaded.set("true".equals(result));
                    signal.countDown();
                });
            });
            if(signal.await(5,TimeUnit.SECONDS) && loaded.get())return;
            Thread.sleep(500);
        }
        throw new AssertionError("Local page not ready");
    }
    void run(Ink app) throws Exception {
        int before=app.state().getJSONArray("items").length();
        Intent launch=new Intent(test.getTargetContext(),MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        Activity a=test.startActivitySync(launch);
        waitPage(a);
        test.report("renderer","initial page ready");
        AtomicBoolean ended=new AtomicBoolean();
        test.runOnMainSync(()->{
            WebViewRenderProcess renderer=find(content(a),WebView.class).getWebViewRenderProcess();
            ended.set(renderer!=null && renderer.terminate());
        });
        if(!ended.get())throw new AssertionError("Dedicated WebView process required");
        Instrumentation.ActivityMonitor monitor=test.addMonitor(MainActivity.class.getName(),null,false);
        try {
            AtomicBoolean pressed=new AtomicBoolean();
            for(int i=0;i<150 && !pressed.get();i++){
                Thread.sleep(350);
                test.runOnMainSync(()->{
                    StartupPanel panel=find(content(a),StartupPanel.class);
                    if(panel==null || find(content(a),WebView.class)!=null)return;
                    Button reload=find(panel,Button.class);
                    if(reload!=null && "重新加载".contentEquals(reload.getText()))pressed.set(reload.performClick());
                });
            }
            if(!pressed.get())throw new AssertionError("No recovery action");
            test.report("renderer","native retry after renderer termination");
            Activity replacement=monitor.waitForActivityWithTimeout(60000);
            if(replacement==null || replacement==a)throw new AssertionError("Expected fresh activity");
            waitPage(replacement);
            if(before!=app.state().getJSONArray("items").length())throw new AssertionError("Tasks changed");
            test.report("renderer","fresh page ready, existing task count preserved");
        } finally { test.removeMonitor(monitor); }
    }
}
