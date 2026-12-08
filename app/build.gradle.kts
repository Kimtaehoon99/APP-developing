import java.net.URI

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}
val productionApiUrl = providers.gradleProperty("productionApiUrl").orElse("https://api.invalid").get()
require(productionApiUrl == "https://api.invalid" || runCatching {
    val uri = URI(productionApiUrl)
    uri.scheme == "https" && !uri.host.isNullOrBlank() && uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null
}.getOrDefault(false)) { "productionApiUrl must be an HTTPS base URL without credentials, query or fragment" }
android {
    namespace = "kr.nurselounge"
    compileSdk = 36
    defaultConfig {
        applicationId = "kr.nurselounge"
        minSdk = 26
        targetSdk = 36
        versionCode = 3
        versionName = "0.1.2"
        buildConfigField("String", "API_URL", "\"${productionApiUrl.replace("\\", "\\\\").replace("\"", "\\\"")}\"")
    }
    buildTypes {
        debug { buildConfigField("String", "API_URL", "\"http://10.0.2.2:8787\"") }
        release { isMinifyEnabled = false }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    testImplementation("junit:junit:4.13.2")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3:1.3.2")
}
