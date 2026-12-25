package app.reelink.mobile;

import android.app.*;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.*;
import org.json.JSONObject;

/** User-initiated work remains visible while the user switches apps. */
public final class Jobs extends Service {
    private static final String CHANNEL="ink_transfers";
    private static final int NOTICE=21;
    private static final int FACTS=PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT;
    private NotificationManager manager;
    private PowerManager.WakeLock wake;
    private Ink app;
    private int latest;
    private boolean working;
    private final Handler main=new Handler(Looper.getMainLooper());
    private long last;

    @Override public void onCreate() {
        super.onCreate();
        app=(Ink)getApplication();
        manager=getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL,"后台任务",NotificationManager.IMPORTANCE_LOW));
        wake=getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"ReelInk:work");
        wake.setReferenceCounted(false);
    }
    private Notification notification(JSONObject job) {
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),FACTS);
        String title=job==null?"准备处理任务":job.optString("title");
        if (title.startsWith("http")) title="视频下载";
        int percent=job==null?0:job.optInt("progress");
        String stage=job==null?"影墨":job.optString("stage");
        Notification.Builder b=new Notification.Builder(this,CHANNEL)
            .setSmallIcon(R.drawable.notice).setContentTitle(title).setContentIntent(open)
            .setContentText(stage+(percent>0?" · "+percent+"%":""))
            .setOnlyAlertOnce(true).setOngoing(true).setVisibility(Notification.VISIBILITY_PRIVATE)
            .setProgress(100,percent,percent==0).setCategory(Notification.CATEGORY_PROGRESS);
        if (job!=null) {
            for(String op : new String[]{"pause","cancel"}) {
                Intent i=new Intent(this,Jobs.class).setAction(op).putExtra("id",job.optString("id"));
                PendingIntent p=PendingIntent.getService(this,job.optString("id").hashCode(),i,FACTS);
                b.addAction(new Notification.Action.Builder(null,op.equals("pause")?"暂停":"取消",p).build());
            }
        }
        return b.build();
    }
    private void show(JSONObject job) {
        long time=SystemClock.elapsedRealtime();
        if(time-last<700 && job.optInt("progress")>0) return;
        last=time;
        manager.notify(NOTICE,notification(job));
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId) {
        latest=startId;
        if(intent!=null && intent.getAction()!=null) {
            try { app.act(intent.getStringExtra("id"),intent.getAction()); }
            catch(Exception ignored) {}
            if (!working) stopSelfResult(startId);
            return START_NOT_STICKY;
        }
        startForeground(NOTICE,notification(null),ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
        if (!working) {
            working=true;
            wake.acquire(6*60*60*1000L);
            process(startId);
        }
        return START_NOT_STICKY;
    }
    private void process(int start) {
        app.worker.execute(()->{
            try { while (app.next(this::show)) { /* queue */ } }
            finally {
                main.post(()->{
                    if (!working) return;
                    if (latest!=start) { process(latest); return; }
                    working=false;
                    if (wake.isHeld()) wake.release();
                    stopForeground(STOP_FOREGROUND_REMOVE);
                    stopSelfResult(start);
                });
            }
        });
    }
    @Override public void onTimeout(int startId,int fgsType) {
        app.pauseQueue("");
        working=false;
        stopForeground(STOP_FOREGROUND_REMOVE);
        stopSelf();
    }
    @Override public void onDestroy() {
        if (wake.isHeld()) wake.release();
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent intent) { return null; }
}
