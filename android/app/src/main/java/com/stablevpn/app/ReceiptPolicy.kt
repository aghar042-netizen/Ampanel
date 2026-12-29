package com.stablevpn.app

/** Receipt limits and file-signature checks. Bytes decide the type, not the picker's MIME hint. */
object ReceiptPolicy {
    const val MAX_BYTES = 5_000_000

    private val JPEG = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte())
    private val PNG = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)

    /** Returns the validated file, or null when the bytes are not a JPEG or PNG. */
    fun inspect(bytes: ByteArray): ReceiptFile? = when {
        bytes.startsWith(JPEG) -> ReceiptFile(bytes, "receipt.jpg", "image/jpeg")
        bytes.startsWith(PNG) -> ReceiptFile(bytes, "receipt.png", "image/png")
        else -> null
    }

    private fun ByteArray.startsWith(prefix: ByteArray): Boolean =
        size >= prefix.size && prefix.indices.all { this[it] == prefix[it] }
}
