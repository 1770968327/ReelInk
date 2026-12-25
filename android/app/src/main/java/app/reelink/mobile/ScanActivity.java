package app.reelink.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.hardware.Camera;
import android.net.Uri;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

/** Only accepts LiteSave invitations. Live frames never leave memory. */
@SuppressWarnings("deprecation")
public final class ScanActivity extends Activity implements SurfaceHolder.Callback {
    private final ExecutorService decoder=Executors.newSingleThreadExecutor();
    private final AtomicBoolean decoding=new AtomicBoolean(false);
    private Camera camera;
    private SurfaceView preview;
    private boolean surface, resumed, opening;
    private long last;
    private int width,height;
    private static final String ALTERNATE="无法使用相机，请改用相册识别或粘贴配对码。";

    static String parse(LuminanceSource src) {
        try{
            Result result=new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src)),
                Collections.singletonMap(DecodeHintType.TRY_HARDER,Boolean.TRUE));
            String code=result.getText();
            if(code!=null&&code.length()<=180&&code.startsWith("reelink1|"))return code;
        }catch(ReaderException|RuntimeException ignored){}
        return null;
    }
    static String image(Context ctx,Uri uri)throws Exception{
        Bitmap b=ImageDecoder.decodeBitmap(ImageDecoder.createSource(ctx.getContentResolver(),uri),(d,info,source)->{
            int w=info.getSize().getWidth(),h=info.getSize().getHeight();
            if(w<1||h<1||w>32768||h>32768)throw new IllegalArgumentException("图片尺寸不受支持。");
            d.setTargetSampleSize(Math.max(1,(Math.max(w,h)+1599)/1600));
            d.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
        });
        int w=b.getWidth(),h=b.getHeight();
        int[] pixels=new int[w*h];
        b.getPixels(pixels,0,w,0,0,w,h);b.recycle();
        String code=parse(new RGBLuminanceSource(w,h,pixels));
        if(code==null)throw new IllegalArgumentException("未识别到配对二维码，请选择清晰截图。");
        return code;
    }
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private void end(String error) {
        setResult(RESULT_CANCELED,new Intent().putExtra("error",error));
        finish();
    }
    @Override protected void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        FrameLayout root=new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        preview=new SurfaceView(this);
        preview.getHolder().addCallback(this);
        root.addView(preview,new FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));
        root.addView(new View(this){
            final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
            @Override protected void onDraw(Canvas c){
                float w=getWidth(),h=getHeight(),d=Math.min(w,h)*.74f;
                RectF box=new RectF((w-d)/2,(h-d)/2,(w+d)/2,(h+d)/2);
                Path mask=new Path();
                mask.setFillType(Path.FillType.EVEN_ODD);
                mask.addRect(0,0,w,h,Path.Direction.CW);
                mask.addRoundRect(box,dp(18),dp(18),Path.Direction.CW);
                paint.setColor(0xA8030D1C);paint.setStyle(Paint.Style.FILL);c.drawPath(mask,paint);
                paint.setColor(Color.WHITE);paint.setStyle(Paint.Style.STROKE);paint.setStrokeWidth(dp(2));
                c.drawRoundRect(box,dp(18),dp(18),paint);
            }
        },new FrameLayout.LayoutParams(-1,-1));
        TextView title=new TextView(this);
        title.setText("扫描电脑上的轻存配对码");title.setTextColor(Color.WHITE);
        title.setTextSize(19);title.setGravity(Gravity.CENTER);
        FrameLayout.LayoutParams top=new FrameLayout.LayoutParams(-1,dp(62),Gravity.TOP);
        top.topMargin=dp(34);root.addView(title,top);
        Button close=new Button(this);close.setText("取消扫码");close.setOnClickListener(v->finish());
        FrameLayout.LayoutParams bottom=new FrameLayout.LayoutParams(dp(156),dp(56),Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
        bottom.bottomMargin=dp(55);root.addView(close,bottom);
        setContentView(root);
        if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)
            requestPermissions(new String[]{Manifest.permission.CAMERA},12);
    }
    @Override public void onRequestPermissionsResult(int code,String[] names,int[] results){
        super.onRequestPermissionsResult(code,names,results);
        if(code==12&&(results.length==0||results[0]!=PackageManager.PERMISSION_GRANTED))end(ALTERNATE);
        else start();
    }
    @Override protected void onResume(){super.onResume();resumed=true;start();}
    @Override protected void onPause(){resumed=false;release();super.onPause();}
    @Override protected void onDestroy(){decoder.shutdownNow();super.onDestroy();}
    @Override public void surfaceCreated(SurfaceHolder h){surface=true;start();}
    @Override public void surfaceChanged(SurfaceHolder h,int format,int w,int height){}
    @Override public void surfaceDestroyed(SurfaceHolder h){surface=false;release();}
    private void release(){
        Camera previous=camera;camera=null;
        if(previous!=null){
            try{previous.setPreviewCallback(null);previous.stopPreview();}catch(RuntimeException ignored){}
            previous.release();
        }
    }
    private void start(){
        if(opening||!surface||!resumed||camera!=null||isFinishing()
            ||checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)return;
        opening=true;
        Thread open=new Thread(()->{
            try {
                Camera raw=Camera.open();
                runOnUiThread(()->setup(raw));
            }catch(Exception e){runOnUiThread(()->{opening=false;end(ALTERNATE);});}
        },"camera-open");
        open.start();
    }
    private void setup(Camera raw) {
        opening=false;
        if(raw==null){end(ALTERNATE);return;}
        if(!surface||!resumed||isFinishing()||isDestroyed()){raw.release();return;}
        camera=raw;
        try{
            Camera.CameraInfo info=new Camera.CameraInfo();
            for(int i=0;i<Camera.getNumberOfCameras();i++){
                Camera.getCameraInfo(i,info);
                if(info.facing==Camera.CameraInfo.CAMERA_FACING_BACK)break;
            }
            int rotation=getWindowManager().getDefaultDisplay().getRotation()*90;
            int angle=(info.orientation-rotation+360)%360;
            camera.setDisplayOrientation(angle);
            Camera.Parameters p=camera.getParameters();
            Camera.Size chosen=p.getSupportedPreviewSizes().stream().min(Comparator.comparingInt(s->Math.abs(s.width*s.height-1280*720))).orElse(null);
            if(chosen==null)throw new IllegalStateException(ALTERNATE);
            width=chosen.width;height=chosen.height;
            p.setPreviewSize(width,height);p.setPreviewFormat(ImageFormat.NV21);
            if(p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(p);
            View parent=(View)preview.getParent();
            int w=angle%180==0?width:height,h=angle%180==0?height:width;
            float factor=Math.max((float)parent.getWidth()/w,(float)parent.getHeight()/h);
            if(factor>0)preview.setLayoutParams(new FrameLayout.LayoutParams(Math.round(w*factor),Math.round(h*factor),Gravity.CENTER));
            camera.setPreviewDisplay(preview.getHolder());
            camera.setPreviewCallback(this::onFrame);
            camera.startPreview();
        }catch(Exception e){release();end(ALTERNATE);}
    }
    private void onFrame(byte[] yuv,Camera raw) {
        long elapsed=SystemClock.elapsedRealtime();
        int w=width,h=height;
        if(raw!=camera || elapsed-last<180 || yuv==null||yuv.length<w*h||!decoding.compareAndSet(false,true))return;
        last=elapsed;
        byte[] luminance=Arrays.copyOf(yuv,w*h);
        decoder.execute(()->{
            try{
                String code=parse(new PlanarYUVLuminanceSource(luminance,w,h,0,0,w,h,false));
                if(code!=null)runOnUiThread(()->{
                    if(raw!=camera||!resumed||isFinishing())return;
                    setResult(RESULT_OK,new Intent().putExtra("invitation",code));finish();
                });
            }finally{decoding.set(false);}
        });
    }
}
