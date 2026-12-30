package desu.inugram.helpers

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings
import androidx.core.content.edit
import desu.inugram.InuConfig
import org.telegram.messenger.FileLog

object SystemPermissions {
    private const val PREFS_NAME = "inugram_permissions"
    private const val KEY_STAGE = "stage"
    private const val STAGE_DONE = 3

    @JvmStatic
    fun onResume(activity: Activity) {
        if (!InuConfig.DIRECT_PERMISSION_SETUP.value) return
        val prefs = InuPrefs.of(PREFS_NAME)
        val stage = prefs.getInt(KEY_STAGE, 0)
        when (stage) {
            0 -> {
                if (!hasAllFilesAccess()) {
                    prefs.edit(commit = true) { putInt(KEY_STAGE, 1) }
                    openAllFilesSettings(activity)
                    return
                }
                if (!canInstallPackages(activity)) {
                    prefs.edit(commit = true) { putInt(KEY_STAGE, 2) }
                    openUnknownSourcesSettings(activity)
                    return
                }
                prefs.edit(commit = true) { putInt(KEY_STAGE, STAGE_DONE) }
            }
            1 -> {
                if (!canInstallPackages(activity)) {
                    prefs.edit(commit = true) { putInt(KEY_STAGE, 2) }
                    openUnknownSourcesSettings(activity)
                    return
                }
                prefs.edit(commit = true) { putInt(KEY_STAGE, STAGE_DONE) }
            }
            2 -> prefs.edit(commit = true) { putInt(KEY_STAGE, STAGE_DONE) }
        }
    }

    @JvmStatic
    fun hasAllFilesAccess(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return true
        return Environment.isExternalStorageManager()
    }

    @JvmStatic
    fun canInstallPackages(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return true
        return context.packageManager.canRequestPackageInstalls()
    }

    @JvmStatic
    fun openAllFilesSettings(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return
        val packageUri = Uri.parse("package:${context.packageName}")
        if (!launch(context, Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION, packageUri))) {
            launch(context, Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION))
        }
    }

    @JvmStatic
    fun openUnknownSourcesSettings(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val packageUri = Uri.parse("package:${context.packageName}")
        if (!launch(context, Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, packageUri))) {
            launch(context, Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, packageUri))
        }
    }

    private fun launch(context: Context, intent: Intent): Boolean {
        if (context !is Activity) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            context.startActivity(intent)
            true
        } catch (e: Exception) {
            FileLog.e(e)
            false
        }
    }
}
