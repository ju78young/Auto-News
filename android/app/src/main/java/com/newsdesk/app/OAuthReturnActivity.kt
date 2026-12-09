package com.newsdesk.app

import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.browser.customtabs.CustomTabsIntent

/** 구글 동의 화면을 Custom Tab 으로 열고 바로 닫히는 얇은 액티비티. */
class OAuthReturnActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val url = intent.getStringExtra("auth_url")
        if (url.isNullOrBlank()) {
            finish()
            return
        }
        try {
            val builder = CustomTabsIntent.Builder()
                .setShowTitle(true)
                .setUrlBarHidingEnabled(true)
            val tab = builder.build()
            tab.intent.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
            tab.launchUrl(this, Uri.parse(url))
        } catch (_: Exception) {
        }
        finish()
    }
}
