import android.content.ComponentName;
import android.content.ContextWrapper;
import android.graphics.Bitmap;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.Base64;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.List;

/** Read-only media session sampler for the USB-connected FiiO's Android shell. */
public final class NowPlaying {
    private String artworkTrack = "";
    private String artwork = "";

    public static void main(String[] args) throws Exception {
        // app_process runs as Android's shell, which already has MEDIA_CONTENT_CONTROL.
        // Use the session service directly because there is no installed Android app context.
        Class<?> services = Class.forName("android.os.ServiceManager");
        IBinder binder = (IBinder) services.getMethod("getService", String.class)
                .invoke(null, "media_session");
        Class<?> stub = Class.forName("android.media.session.ISessionManager$Stub");
        Object manager = stub.getMethod("asInterface", IBinder.class).invoke(null, binder);
        Method getSessions = Class.forName("android.media.session.ISessionManager")
                .getMethod("getSessions", ComponentName.class, int.class);
        ContextWrapper context = new ContextWrapper(null);
        NowPlaying reader = new NowPlaying();
        boolean once = args.length > 0 && args[0].equals("--once");
        do {
            List<?> tokens = (List<?>) getSessions.invoke(manager, null, 0);
            List<MediaController> controllers = new ArrayList<>();
            for (Object token : tokens) {
                controllers.add(new MediaController(context, (MediaSession.Token) token));
            }
            System.out.println(reader.snapshot(controllers));
            if (!once) SystemClock.sleep(1250);
        } while (!once);
    }

    private JSONObject snapshot(List<MediaController> controllers) throws Exception {
        MediaController paused = null;
        for (MediaController controller : controllers) {
            PlaybackState playback = controller.getPlaybackState();
            if (playback == null) continue;
            int state = playback.getState();
            if (state == PlaybackState.STATE_PLAYING || state == PlaybackState.STATE_BUFFERING) {
                MediaMetadata metadata = controller.getMetadata();
                if (metadata != null) {
                    return track(controller, metadata,
                            state == PlaybackState.STATE_PLAYING ? "playing" : "buffering");
                }
            }
            if (paused == null && state == PlaybackState.STATE_PAUSED) paused = controller;
        }
        if (paused != null) {
            MediaMetadata metadata = paused.getMetadata();
            if (metadata != null) return track(paused, metadata, "paused");
        }
        artworkTrack = "";
        artwork = "";
        return new JSONObject().put("status", "idle");
    }

    private JSONObject track(MediaController controller, MediaMetadata metadata, String state)
            throws Exception {
        String title = field(metadata, MediaMetadata.METADATA_KEY_TITLE,
                MediaMetadata.METADATA_KEY_DISPLAY_TITLE);
        String artist = field(metadata, MediaMetadata.METADATA_KEY_ARTIST,
                MediaMetadata.METADATA_KEY_ALBUM_ARTIST, MediaMetadata.METADATA_KEY_DISPLAY_SUBTITLE);
        String album = field(metadata, MediaMetadata.METADATA_KEY_ALBUM);
        String key = controller.getPackageName() + "\u0000" + title + "\u0000" + artist + "\u0000" + album;
        if (!key.equals(artworkTrack)) {
            artworkTrack = key;
            artwork = "";
        }

        JSONObject result = new JSONObject().put("status", state).put("title", title)
                .put("artist", artist).put("album", album);
        if (artwork.isEmpty()) {
            Bitmap cover = metadata.getBitmap(MediaMetadata.METADATA_KEY_ALBUM_ART);
            if (cover == null) cover = metadata.getBitmap(MediaMetadata.METADATA_KEY_ART);
            if (cover == null) cover = metadata.getBitmap(MediaMetadata.METADATA_KEY_DISPLAY_ICON);
            if (cover != null) artwork = encodeCover(cover);
            // Omit unchanged images. The host keeps the latest image for this track.
            if (!artwork.isEmpty()) result.put("cover", artwork);
        }
        return result;
    }

    private static String field(MediaMetadata metadata, String... keys) {
        for (String key : keys) {
            String value = metadata.getString(key);
            if (value != null && !value.trim().isEmpty()) return value.trim();
        }
        return "";
    }

    private static String encodeCover(Bitmap cover) {
        int size = Math.max(cover.getWidth(), cover.getHeight());
        if (size > 256) {
            int width = Math.max(1, cover.getWidth() * 256 / size);
            int height = Math.max(1, cover.getHeight() * 256 / size);
            cover = Bitmap.createScaledBitmap(cover, width, height, true);
        }
        ByteArrayOutputStream image = new ByteArrayOutputStream();
        if (!cover.compress(Bitmap.CompressFormat.JPEG, 89, image)) return "";
        return Base64.encodeToString(image.toByteArray(), Base64.NO_WRAP);
    }
}
