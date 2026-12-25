plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "deskmate.phone"
    compileSdk = 35
    defaultConfig {
        applicationId = "deskmate.phone"
        minSdk = 29
        targetSdk = 35
        versionCode = 2
        versionName = "1.1"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }
    // Android runs a debuggable app much slower, animations most of all. The key stays the debug one, so a new version installs over the last one.
    buildTypes { debug { isDebuggable = false } }
    lint { checkReleaseBuilds = false }  // a full-speed build asks for it, and its tool is not in the offline folder
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    // the tests run the real app on this PC; Android itself comes from a folder next to the SDK
    testOptions.unitTests {
        isIncludeAndroidResources = true
        all {
            it.maxHeapSize = "3g"
            it.systemProperty("robolectric.offline", "true")
            it.systemProperty("robolectric.dependency.dir", sdkDirectory.resolveSibling("robolectric").path)
            it.systemProperty("robolectric.pixelCopyRenderMode", "hardware")
            it.systemProperty("shots", System.getenv("SHOTS") ?: "")
        }
    }
}

// Cargo builds the same models for the phone and for the host JVM used by Robolectric.
val rustDir = rootProject.file("../rust")
val hostOs = System.getProperty("os.name")
val windowsHost = hostOs.startsWith("Windows")
val hostTag = when {
    windowsHost -> "windows-x86_64"
    hostOs.startsWith("Mac") -> "darwin-x86_64"
    else -> "linux-x86_64"
}
val ndk = System.getenv("ANDROID_NDK_HOME")?.let { file(it) }
    ?: android.sdkDirectory.resolve("ndk/27.2.12479018")
val toolchain = ndk.resolve("toolchains/llvm/prebuilt/$hostTag/bin")
val cargoHome = System.getenv("CARGO_HOME") ?: System.getProperty("user.home") + "/.cargo"
val cargo = file("$cargoHome/bin/" + if (windowsHost) "cargo.exe" else "cargo")
val platforms = mapOf(
    "arm64-v8a" to "aarch64-linux-android", "armeabi-v7a" to "armv7-linux-androideabi"
)
val nativeLibs = layout.buildDirectory.dir("generated/native/jniLibs")
val buildNative = tasks.register<Exec>("buildNative") {
    workingDir(rustDir)
    inputs.files(fileTree(rustDir) { include("src/**", "Cargo.toml", "Cargo.lock") })
    inputs.property("platforms", platforms)
    outputs.dir(nativeLibs)
    environment("CARGO_TARGET_DIR", rustDir.resolve("target"))
    for (target in platforms.values) {
        val clang = target.replace("armv7-", "armv7a-") + "29-clang" + if (windowsHost) ".cmd" else ""
        val key = target.uppercase().replace('-', '_')
        environment("CARGO_TARGET_${key}_LINKER", toolchain.resolve(clang))
    }
    // No folder names of this PC in the library.
    environment("CARGO_ENCODED_RUSTFLAGS", listOf("-Clink-arg=-Wl,-z,max-page-size=16384", "--remap-path-prefix=${System.getProperty("user.home")}=~",
        "--remap-path-prefix=${rustDir.canonicalFile.parent}=deskmate").joinToString("\u001f"))
    executable = if (cargo.isFile) cargo.path else "cargo"
    args("build", "--release", "--locked", "--no-default-features")
    platforms.values.forEach { args("--target", it) }
    doLast {
        for ((abi, target) in platforms) {
            val dest = nativeLibs.get().dir(abi).asFile
            dest.mkdirs()
            rustDir.resolve("target/$target/release/libdeskmate_ui.so").copyTo(dest.resolve("libdeskmate_ui.so"), overwrite = true)
        }
    }
}
android.sourceSets["main"].jniLibs.srcDir(nativeLibs)
tasks.named("preBuild").configure { dependsOn(buildNative) }

val testDir = layout.buildDirectory.dir("native-test")
val testLibrary = testDir.map { it.file("release/" + System.mapLibraryName("deskmate_ui")).asFile }
val buildNativeTest = tasks.register<Exec>("buildNativeTest") {
    workingDir(rustDir)
    inputs.files(fileTree(rustDir) { include("src/**", "Cargo.toml", "Cargo.lock") })
    outputs.file(testLibrary)
    executable = if (cargo.isFile) cargo.path else "cargo"
    args("build", "--release", "--locked", "--no-default-features", "--target-dir", testDir.get().asFile)
}
tasks.withType<Test>().configureEach {
    dependsOn(buildNativeTest)
    systemProperty("deskmate.testLibrary", testLibrary.get().absolutePath)
}

dependencies {
    val bom = platform("androidx.compose:compose-bom:2024.10.01")
    implementation(bom)
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.foundation:foundation")
    testImplementation(bom)
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
}
