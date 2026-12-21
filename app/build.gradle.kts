import java.util.Base64
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// ---- Signing: the same key every build, so a new APK installs over the old one.
// 1. GitHub Actions: secrets MAX_KEYSTORE_BASE64 / MAX_KEYSTORE_PASSWORD / MAX_KEY_ALIAS / MAX_KEY_PASSWORD
// 2. On your own computer: keystore/max-release.jks + keystore/keystore.properties (make_keystore.sh makes them)
// 3. Neither: the debug key (works, but a build from another computer won't install over it)
val keystoreFromEnv: String? = System.getenv("MAX_KEYSTORE_BASE64")?.takeIf { it.isNotBlank() }
val keystoreFile: File = rootProject.file("keystore/max-release.jks")
val keystorePropsFile: File = rootProject.file("keystore/keystore.properties")
val keystoreProps = Properties().apply {
    if (keystorePropsFile.exists()) keystorePropsFile.inputStream().use { load(it) }
}
val haveReleaseKey: Boolean = keystoreFromEnv != null || (keystoreFile.exists() && keystorePropsFile.exists())

base {
    archivesName.set("max-phone")
}

android {
    namespace = "io.maxbuddy.phone"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.maxbuddy.phone"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }

    signingConfigs {
        create("release") {
            if (keystoreFromEnv != null) {
                val decoded = File(project.layout.buildDirectory.get().asFile, "signing/max-release.jks")
                decoded.parentFile.mkdirs()
                decoded.writeBytes(Base64.getMimeDecoder().decode(keystoreFromEnv))
                storeFile = decoded
                storePassword = System.getenv("MAX_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("MAX_KEY_ALIAS")?.takeIf { it.isNotBlank() } ?: "max"
                keyPassword = System.getenv("MAX_KEY_PASSWORD")?.takeIf { it.isNotBlank() }
                    ?: System.getenv("MAX_KEYSTORE_PASSWORD")
            } else if (haveReleaseKey) {
                storeFile = keystoreFile
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias", "max")
                keyPassword = keystoreProps.getProperty("keyPassword", keystoreProps.getProperty("storePassword"))
            }
        }
    }

    buildTypes {
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = if (haveReleaseKey) signingConfigs.getByName("release")
                            else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    lint {
        // A lint warning should never stop you from getting the APK.
        abortOnError = false
        checkReleaseBuilds = false
    }
}

tasks.withType<org.jetbrains.kotlin.gradle.tasks.KotlinCompile>().configureEach {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.webkit:webkit:1.12.1")   // origin-scoped page <-> app messages (bridge v2)
}
