package desu.inugram.helpers.media

import desu.inugram.InuConfig
import org.telegram.messenger.FileLog
import org.telegram.ui.ChatActivity
import org.telegram.ui.Components.ChatAttachAlert

object DocumentPickerHelper {
    @JvmStatic
    fun launch(alert: ChatAttachAlert): Boolean {
        if (!InuConfig.SYSTEM_FILE_PICKER.value) return false
        val activity = alert.baseFragment as? ChatActivity ?: return false
        try {
            activity.startDocumentSelectActivity()
        } catch (e: Exception) {
            FileLog.e(e)
            return false
        }
        alert.dismiss(true)
        return true
    }
}
