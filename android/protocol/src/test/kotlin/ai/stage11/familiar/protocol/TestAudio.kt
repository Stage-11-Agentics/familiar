package ai.stage11.familiar.protocol

// *(w17, the verifier's item 47)* The live path hands every buffer's earliest time over explicitly: the functions it
// calls have no default, so dropping it there does not compile. Tests that need no earliest of their own give the
// buffer's time for it, as an input with no checked timestamp does ([StampAnchors]). These live in tests only.

internal fun SessionEngine.audio(pcm: ByteArray, capturedAt: Long) = audio(pcm, capturedAt, capturedAt)

internal fun Sessions.audio(input: Long, pcm: ByteArray, capturedAt: Long) = audio(input, pcm, capturedAt, capturedAt)
