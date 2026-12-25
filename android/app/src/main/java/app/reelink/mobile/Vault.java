package app.reelink.mobile;

import android.content.*;
import android.security.keystore.*;
import android.util.Base64;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

/** Each sealed entry is bound to a purpose. The key never leaves Android Keystore. */
final class Vault {
    private static final String ALIAS="reelink.android.user";
    private final SharedPreferences storage;
    Vault(Context ctx) { storage=ctx.getSharedPreferences("vault",Context.MODE_PRIVATE); }

    private SecretKey key() throws Exception {
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if (store.containsAlias(ALIAS)) return (SecretKey)store.getKey(ALIAS,null);
        KeyGenerator generator=KeyGenerator.getInstance("AES","AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return generator.generateKey();
    }
    boolean has(String name) { return storage.contains(name); }
    synchronized void save(String name, String value) throws Exception {
        if (value.isEmpty()) {
            if (!storage.edit().remove(name).commit()) throw new IOException("vault");
            return;
        }
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,key());
        cipher.updateAAD(name.getBytes(StandardCharsets.UTF_8));
        String encoded=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+"."+
            Base64.encodeToString(cipher.doFinal(value.getBytes(StandardCharsets.UTF_8)),Base64.NO_WRAP);
        if (!storage.edit().putString(name,encoded).commit()) throw new IOException("vault");
    }
    synchronized String read(String name) throws Exception {
        String raw=storage.getString(name,null);
        if (raw==null) return "";
        try {
            String[] parts=raw.split("\\.",2);
            Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));
            cipher.updateAAD(name.getBytes(StandardCharsets.UTF_8));
            return new String(cipher.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)), StandardCharsets.UTF_8);
        } catch (Exception e) { throw new IllegalStateException("无法读取安全凭据，请在「我的」重新设置。"); }
    }
}
