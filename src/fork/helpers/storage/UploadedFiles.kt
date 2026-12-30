package desu.inugram.helpers.storage

import desu.inugram.helpers.InuPrefs
import java.io.File
import org.telegram.messenger.ApplicationLoader
import org.telegram.messenger.FileLoader
import org.telegram.messenger.FileLog

// entiny: files the user chose to upload belong to them, even when they live inside telegram's storage folders
object UploadedFiles {
    private const val PREFS = "inugram_uploaded_files"
    private const val KEY = "paths"

    private val prefs by lazy { InuPrefs.of(PREFS) }
    private val paths = HashSet<String>()

    @Volatile
    private var loaded = false

    @JvmStatic
    fun protect(location: String?) {
        if (location.isNullOrEmpty()) return
        try {
            val file = File(location)
            if (!file.isFile) return
            val key = key(file) ?: return
            if (isInternal(key)) return
            synchronized(paths) {
                load()
                if (paths.add(key)) save()
            }
        } catch (e: Throwable) {
            FileLog.e(e)
        }
    }

    @JvmStatic
    fun isProtected(file: File?): Boolean {
        if (file == null) return false
        return try {
            synchronized(paths) {
                load()
                if (paths.isEmpty()) {
                    false
                } else {
                    val key = key(file)
                    key != null && key in paths
                }
            }
        } catch (e: Throwable) {
            FileLog.e(e)
            false
        }
    }

    private fun load() {
        if (loaded) return
        loaded = true
        paths.addAll(prefs.getStringSet(KEY, emptySet()).orEmpty())
    }

    private fun save() {
        prefs.edit().putStringSet(KEY, HashSet(paths)).apply()
    }

    private fun key(file: File): String? =
        runCatching { file.canonicalPath }.getOrNull() ?: runCatching { file.absolutePath }.getOrNull()

    private fun isInternal(key: String): Boolean {
        val context = ApplicationLoader.applicationContext
        val roots = listOfNotNull(
            context.filesDir?.parentFile,
            context.cacheDir,
            context.externalCacheDir,
            runCatching { context.codeCacheDir }.getOrNull(),
            runCatching { FileLoader.getDirectory(FileLoader.MEDIA_DIR_CACHE) }.getOrNull(),
        ).mapNotNull(::key).distinct()
        return roots.any { key == it || key.startsWith(it + File.separator) }
    }
}
