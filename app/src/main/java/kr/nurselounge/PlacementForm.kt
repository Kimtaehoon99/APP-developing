package kr.nurselounge

import java.net.URI

/** Normalize user input before sending the server's integer-based placement contract. */
data class PlacementForm(
    val sponsor: String,
    val title: String,
    val body: String,
    val url: String,
    val fee: String,
    val days: String,
) {
    fun normalized() = copy(
        sponsor = sponsor.trim(), title = title.trim(), body = body.trim(),
        url = url.trim(), fee = fee.trim(), days = days.trim(),
    )

    fun feeValue(): Int? {
        val value = fee.trim()
        if (!Regex("(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)").matches(value)) return null
        return value.replace(",", "").toIntOrNull()
    }

    fun daysValue(): Int? = days.trim().takeIf { Regex("[0-9]+").matches(it) }?.toIntOrNull()

    fun errors(): Map<String, String> {
        val value = normalized()
        val errors = linkedMapOf<String, String>()
        if (value.sponsor.length !in 2..80) errors["sponsor"] = "광고주·병원명을 2~80자로 입력해주세요."
        if (value.title.length !in 2..100) errors["title"] = "제목을 2~100자로 입력해주세요."
        if (value.body.length !in 5..1000) errors["body"] = "안내 내용을 5~1,000자로 입력해주세요."
        val uri = runCatching { URI(value.url) }.getOrNull()
        if (value.url.length !in 10..500 || uri == null ||
            !uri.scheme.equals("https", ignoreCase = true) || uri.host.isNullOrBlank() ||
            uri.rawUserInfo != null
        ) errors["url"] = "https://로 시작하는 정상 주소를 입력해주세요. 예: https://example.org"
        if (feeValue() !in 0..100_000_000) errors["fee"] = "계약금액을 0~100,000,000원으로 입력해주세요. 무료 테스트는 0, 쉼표는 사용 가능해요."
        if (daysValue() !in 1..90) errors["days"] = "노출 기간을 1~90일의 정수로 입력해주세요."
        return errors
    }
}
