package app.reelink.mobile;

import android.content.Context;
import android.content.ContextWrapper;
import android.system.Os;
import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Arrays;
import org.json.JSONObject;

/** Reproduces interrupted writes only in a disposable, private copy of the cache. */
final class CheckCache {
    static void run(Probe test, Ink app) throws Exception {
        app.engine.prepare();
        File dir=Files.createTempDirectory(app.getCacheDir().toPath(),"verify-cache-").toFile();
        Context isolated=new ContextWrapper(app) {
            @Override public File getNoBackupFilesDir() { return dir; }
        };
        try {
            JSONObject spec;
            try (InputStream data=app.getAssets().open("catalog.json")) {
                spec=new JSONObject(new String(Engine.bytes(data,4096),StandardCharsets.UTF_8));
            }
            File privateData=new File(dir,"preserved.txt");
            byte[] original={8,13,21,34};
            Files.write(privateData.toPath(),original);
            File root=new File(dir,"engine");
            File runtime=new File(root,"runtime-"+spec.getString("runtime").substring(0,20));
            File worker=new File(root,"worker-"+spec.getString("worker").substring(0,20));
            new Engine(isolated).prepare();
            File main=new File(worker,"worker.py"), link=new File(runtime,"ff/usr/lib/libavdevice.so.61");
            if(!Files.isSymbolicLink(link.toPath()))throw new AssertionError("expected FFmpeg link");
            String expected=Os.readlink(link.getAbsolutePath());
            File lib=link.getCanonicalFile();
            if(!lib.getAbsolutePath().startsWith(runtime.getCanonicalPath()+"/"))
                throw new AssertionError("fixture outside test runtime");
            byte[] source=Files.readAllBytes(main.toPath()), binary=Files.readAllBytes(lib.toPath());
            if(source.length<256 || binary.length<1000)throw new AssertionError("incomplete fixture");
            // Confirm a healthy runtime is reused, and repair only the truncated script.
            File marker=new File(runtime,"cache-probe");
            Files.write(marker.toPath(),original);
            Files.delete(main.toPath());
            Files.write(main.toPath(),new byte[0]);
            if(!main.setReadOnly())throw new AssertionError("permissions");
            new Engine(isolated).prepare();
            if(!Arrays.equals(source,Files.readAllBytes(main.toPath())) || !marker.exists())
                throw new AssertionError("expected only worker to be repaired");
            test.report("auto-repair","worker restored, intact runtime retained");
            // A broken native symlink must also trigger component replacement.
            File saved=new File(worker,"cache-probe");
            Files.write(saved.toPath(),original);
            Files.delete(link.toPath());
            Os.symlink("missing.so",link.getAbsolutePath());
            new Engine(isolated).prepare();
            if(!expected.equals(Os.readlink(link.getAbsolutePath())) || marker.exists() || !saved.exists()
                || !Arrays.equals(binary,Files.readAllBytes(link.toPath()))
                || !Arrays.equals(original,Files.readAllBytes(privateData.toPath())))
                throw new AssertionError("runtime recovery");
            test.report("auto-repair","native link restored, intact worker and unrelated files retained");
        } finally {
            Engine.remove(dir);
        }
    }
}
