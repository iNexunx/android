package desu.inugram.helpers.storage

import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.util.UUID
import org.telegram.messenger.AndroidUtilities
import org.telegram.messenger.ApplicationLoader
import org.telegram.messenger.FileLoader
import org.telegram.messenger.FileLog

// entiny: upload from an app-owned cache copy so clearing app storage removes it while the chosen file stays untouched
object UploadCache {
    private const val BUFFER_SIZE = 64 * 1024
    private const val FALLBACK_NAME = "file"

    @JvmStatic
    fun copyToCache(location: String?): String? {
        if (location.isNullOrEmpty()) return null
        val source = File(location)
        try {
            if (!source.isFile || !source.canRead()) return null
            val length = source.length()
            if (length <= 0) return null
            if (isAppOwned(source)) return location
            val folder = File(AndroidUtilities.getSharingDirectory(), UUID.randomUUID().toString())
            val target = File(folder, safeName(source.name))
            if (!folder.mkdirs()) return null
            try {
                var copied = 0L
                FileInputStream(source).use { input ->
                    FileOutputStream(target).use { output ->
                        val buffer = ByteArray(BUFFER_SIZE)
                        while (true) {
                            val read = input.read(buffer)
                            if (read < 0) break
                            output.write(buffer, 0, read)
                            copied += read
                        }
                    }
                }
                if (copied != length || target.length() != length) {
                    target.delete()
                    folder.delete()
                    return null
                }
                return target.absolutePath
            } catch (e: Throwable) {
                target.delete()
                folder.delete()
                FileLog.e(e)
                return null
            }
        } catch (e: Throwable) {
            FileLog.e(e)
            return null
        }
    }

    private fun safeName(raw: String?): String {
        val fixed = FileLoader.fixFileName(raw).orEmpty().trim()
        return if (fixed.isEmpty() || fixed == "." || fixed == "..") FALLBACK_NAME else fixed
    }

    private fun isAppOwned(file: File): Boolean {
        val context = ApplicationLoader.applicationContext ?: return false
        val roots = ArrayList<File>()
        context.filesDir?.parentFile?.let { roots.add(it) }
        context.cacheDir?.let { roots.add(it) }
        runCatching { context.codeCacheDir }.getOrNull()?.let { roots.add(it) }
        runCatching { context.getExternalFilesDir(null) }.getOrNull()?.parentFile?.let { roots.add(it) }
        runCatching { context.externalCacheDir }.getOrNull()?.let { dir ->
            roots.add(dir)
            dir.parentFile?.let { roots.add(it) }
        }
        for (type in FileLoader.MEDIA_DIR_IMAGE..FileLoader.MEDIA_DIR_STORIES) {
            runCatching { FileLoader.getDirectory(type) }.getOrNull()?.let { roots.add(it) }
        }
        runCatching { AndroidUtilities.getSharingDirectory() }.getOrNull()?.let { roots.add(it) }

        val path = canonical(file) ?: return false
        return roots.any { root ->
            val rootPath = canonical(root) ?: return@any false
            path == rootPath || path.startsWith(rootPath + File.separator)
        }
    }

    private fun canonical(file: File): String? =
        runCatching { file.canonicalPath }.getOrNull() ?: runCatching { file.absolutePath }.getOrNull()
}
