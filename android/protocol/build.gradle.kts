import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("org.jetbrains.kotlin.jvm")
}

java {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
}

kotlin {
    compilerOptions { jvmTarget.set(JvmTarget.JVM_17) }
}

dependencies {
    api("com.squareup.okhttp3:okhttp:4.12.0")
    api("org.jetbrains.kotlinx:kotlinx-serialization-json:1.13.0")
    testImplementation(kotlin("test"))
    // (w17) A pure-Java Opus (libopus ported): the JVM tests' encoder and decoder; never in the app.
    testImplementation("io.github.jaredmdobson:concentus:1.0.2")
}

tasks.test {
    useJUnitPlatform()
    // The end-to-end test runs only when a server is named (android/tools/e2e.sh does it).
    (project.findProperty("familiarE2eWs") as String?)?.let { systemProperty("familiar.e2e.ws", it) }
    (project.findProperty("familiarE2eCodec") as String?)?.let { systemProperty("familiar.e2e.codec", it) }
    // (w15) The server scripts a speaker's request for no AIs (fake_server.py --no-ais-every): RulesEndToEndTest runs.
    (project.findProperty("familiarE2eNoAis") as String?)?.let { systemProperty("familiar.e2e.noais", it) }
    testLogging { events("passed", "skipped", "failed"); showStandardStreams = true }
}
