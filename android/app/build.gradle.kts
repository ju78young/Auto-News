import java.util.Properties
import org.gradle.api.GradleException

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// 구글 OAuth 클라이언트 ID 는 코드에 넣지 않는다.
// android/oauth.properties(깃 제외) 또는 NEWSDESK_GOOGLE_CLIENT_ID 환경변수에서 읽는다.
fun googleClientId(): String {
    System.getenv("NEWSDESK_GOOGLE_CLIENT_ID")?.takeIf { it.isNotBlank() }?.let { return it }
    val f = rootProject.file("oauth.properties")
    if (f.exists()) {
        val p = Properties()
        f.inputStream().use { p.load(it) }
        return p.getProperty("google_client_id", "")
    }
    return ""
}

// ── v2.2.3 릴리즈 서명 ───────────────────────────────────────────────────────
// 키스토어 파일·비밀번호는 저장소에 절대 커밋하지 않는다.
//   Gradle 속성(-PNEWSDESK_KEYSTORE_PATH=... 또는 gradle.properties) 또는 환경변수에서 읽는다.
//     NEWSDESK_KEYSTORE_PATH / NEWSDESK_KEYSTORE_PASSWORD / NEWSDESK_KEY_ALIAS / NEWSDESK_KEY_PASSWORD
//   릴리즈 빌드에 서명 설정이 없으면 명확한 설정 오류로 실패한다.
//   로컬 시험용으로만 -PallowDebugSigning=true 로 디버그 키 서명을 허용한다(정식 배포 금지).
fun signingValue(name: String): String? =
    (project.findProperty(name) as String?)?.takeIf { it.isNotBlank() }
        ?: System.getenv(name)?.takeIf { it.isNotBlank() }

val releaseKeystorePath = signingValue("NEWSDESK_KEYSTORE_PATH")
val releaseKeystorePassword = signingValue("NEWSDESK_KEYSTORE_PASSWORD")
val releaseKeyAlias = signingValue("NEWSDESK_KEY_ALIAS")
val releaseKeyPassword = signingValue("NEWSDESK_KEY_PASSWORD")
val allowDebugSigning = (project.findProperty("allowDebugSigning") as String?)?.equals("true", ignoreCase = true)
    ?: (System.getenv("NEWSDESK_ALLOW_DEBUG_SIGNING")?.equals("true", ignoreCase = true) ?: false)
val releaseKeystoreFile = releaseKeystorePath?.let { file(it) }
val releaseSigningReady = !releaseKeystorePath.isNullOrBlank() && releaseKeystoreFile?.exists() == true &&
    !releaseKeystorePassword.isNullOrBlank() && !releaseKeyAlias.isNullOrBlank() && !releaseKeyPassword.isNullOrBlank()

val buildsReleaseVariant = gradle.startParameter.taskNames.any { t ->
    val name = t.substringAfterLast(':').lowercase()
    name.contains("release") || name == "build" || name == "assemble" || name == "bundle" ||
        name == "install" || name == "publish"
}
if (buildsReleaseVariant && !releaseSigningReady && !allowDebugSigning) {
    val missing = buildList {
        if (releaseKeystorePath.isNullOrBlank()) add("NEWSDESK_KEYSTORE_PATH")
        else if (releaseKeystoreFile?.exists() != true) add("키스토어 파일 없음: $releaseKeystorePath")
        if (releaseKeystorePassword.isNullOrBlank()) add("NEWSDESK_KEYSTORE_PASSWORD")
        if (releaseKeyAlias.isNullOrBlank()) add("NEWSDESK_KEY_ALIAS")
        if (releaseKeyPassword.isNullOrBlank()) add("NEWSDESK_KEY_PASSWORD")
    }
    throw GradleException(
        "릴리즈 서명 설정이 없습니다: ${missing.joinToString(", ")}\n" +
            "  키스토어 경로·비밀번호·별칭을 Gradle 속성(-P이름=값) 또는 환경변수로 넘기세요.\n" +
            "  예) NEWSDESK_KEYSTORE_PATH=/path/newsdesk-release.jks NEWSDESK_KEYSTORE_PASSWORD=*** " +
            "NEWSDESK_KEY_ALIAS=newsdesk NEWSDESK_KEY_PASSWORD=*** ./gradlew :app:assembleRelease\n" +
            "  로컬 시험 빌드에서만 디버그 키 서명을 허용하려면 -PallowDebugSigning=true 를 추가하세요(정식 배포 금지)."
    )
}

android {
    namespace = "com.newsdesk.app"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.newsdesk.app"
        minSdk = 26
        targetSdk = 34
        versionCode = (System.getenv("NEWSDESK_VERSION_CODE") ?: "25").toInt()
        versionName = System.getenv("NEWSDESK_VERSION_NAME") ?: "2.2.5"
        buildConfigField("String", "GOOGLE_CLIENT_ID", "\"${googleClientId()}\"")
    }

    buildFeatures { buildConfig = true }

    signingConfigs {
        getByName("debug") {
            val candidates = listOfNotNull(
                System.getenv("NEWSDESK_KEYSTORE"),
                System.getenv("HOME")?.let { "$it/.android/debug.keystore" },
                "/workspace/.android/debug.keystore"
            )
            candidates.map { File(it) }.firstOrNull { it.exists() }?.let {
                storeFile = it
                storePassword = "android"
                keyAlias = "androiddebugkey"
                keyPassword = "android"
            }
        }
        create("release") {
            if (releaseSigningReady) {
                releaseKeystoreFile?.let { storeFile = it }
                releaseKeystorePassword?.let { storePassword = it }
                releaseKeyAlias?.let { keyAlias = it }
                releaseKeyPassword?.let { keyPassword = it }
            }
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("debug")
        }
        release {
            isMinifyEnabled = false
            // 서명 설정이 있으면 릴리즈 키, 로컬 시험용 -PallowDebugSigning=true 일 때만 디버그 키
            signingConfig = when {
                releaseSigningReady -> signingConfigs.getByName("release")
                allowDebugSigning -> signingConfigs.getByName("debug")
                else -> null
            }
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("androidx.core:core-ktx:1.12.0")
    implementation("androidx.activity:activity-ktx:1.8.2")
    implementation("androidx.browser:browser:1.7.0")
}
