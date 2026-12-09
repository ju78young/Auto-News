package com.newsdesk.app

import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/**
 * 구글 드라이브 백업(앱 전용 공간 appDataFolder).
 *
 * 폰이 PC 서버(사내망)에 닿지 않을 때도, 작성한 내용을 내 구글 계정에 백업/복원할 수 있게 한다.
 * 파일은 사용자 드라이브 화면에는 보이지 않는 앱 전용 공간에 저장된다(스코프: drive.file).
 */
class DriveClient(private val auth: GoogleAuth) {

    companion object {
        const val FILE_NAME = "NewsDesk_Phone_Backup.json"
        private const val API = "https://www.googleapis.com/drive/v3"
        private const val UPLOAD = "https://www.googleapis.com/upload/drive/v3"
    }

    fun saveBackup(json: String): String {
        val token = auth.accessToken() ?: throw IllegalStateException("구글 연결이 필요합니다.")
        val existing = findFileId(token)
        val boundary = "newsdesk" + System.currentTimeMillis()
        val meta = JSONObject().apply {
            put("name", FILE_NAME)
            put("mimeType", "application/json")
            if (existing == null) put("parents", listOf("appDataFolder"))
        }
        val body = StringBuilder()
            .append("--$boundary\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n")
            .append(meta.toString())
            .append("\r\n--$boundary\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n")
            .append(json)
            .append("\r\n--$boundary--\r\n")
            .toString().toByteArray(Charsets.UTF_8)
        val url = if (existing == null)
            "$UPLOAD/files?uploadType=multipart&fields=id,modifiedTime"
        else
            "$UPLOAD/files/$existing?uploadType=multipart&fields=id,modifiedTime"
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = if (existing == null) "POST" else "PATCH"
        conn.setRequestProperty("Authorization", "Bearer $token")
        conn.setRequestProperty("Content-Type", "multipart/related; boundary=$boundary")
        conn.doOutput = true
        conn.connectTimeout = 30_000
        conn.readTimeout = 60_000
        conn.outputStream.use { it.write(body) }
        val code = conn.responseCode
        val text = (if (code in 200..299) conn.inputStream else conn.errorStream)
            ?.bufferedReader()?.use { it.readText() }.orEmpty()
        if (code !in 200..299) throw IllegalStateException("드라이브 업로드 실패($code): ${text.take(200)}")
        return JSONObject(text).optString("modifiedTime")
    }

    fun loadBackup(): String? {
        val token = auth.accessToken() ?: throw IllegalStateException("구글 연결이 필요합니다.")
        val id = findFileId(token) ?: return null
        val conn = URL("$API/files/$id?alt=media").openConnection() as HttpURLConnection
        conn.setRequestProperty("Authorization", "Bearer $token")
        conn.connectTimeout = 30_000
        conn.readTimeout = 60_000
        if (conn.responseCode !in 200..299) return null
        return conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
    }

    private fun findFileId(token: String): String? {
        val q = URLEncoder.encode("name='$FILE_NAME' and 'appDataFolder' in parents and trashed=false", "UTF-8")
        val conn = URL("$API/files?spaces=appDataFolder&q=$q&fields=files(id,name,modifiedTime)").openConnection() as HttpURLConnection
        conn.setRequestProperty("Authorization", "Bearer $token")
        conn.connectTimeout = 20_000
        if (conn.responseCode !in 200..299) return null
        val text = BufferedReader(InputStreamReader(conn.inputStream, "UTF-8")).use { it.readText() }
        val files = JSONObject(text).optJSONArray("files") ?: return null
        return if (files.length() > 0) files.getJSONObject(0).optString("id") else null
    }
}
