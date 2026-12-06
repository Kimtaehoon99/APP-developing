package kr.nurselounge

import org.junit.Assert.*
import org.junit.Test

class PlacementFormTest {
    private fun valid() = PlacementForm("테스트병원", "간호사 채용 안내", "테스트용 채용 안내입니다.", "https://example.org/jobs", "100000", "30")

    @Test fun blankFieldsExplainEveryMissingRequirement() {
        val errors = PlacementForm("", "", "", "", "", "").errors()
        assertEquals(setOf("sponsor", "title", "body", "url", "fee", "days"), errors.keys)
        assertTrue(errors.getValue("fee").contains("무료 테스트는 0"))
    }

    @Test fun formattedAmountBecomesTheServersIntegerAmount() {
        val form = valid().copy(fee=" 100,000 ", days=" 30 ", sponsor=" 테스트병원 ", url=" https://example.org/jobs ")
        assertTrue(form.errors().isEmpty())
        assertEquals(100000, form.feeValue())
        assertEquals(30, form.daysValue())
        assertEquals("테스트병원", form.normalized().sponsor)
        assertEquals("https://example.org/jobs", form.normalized().url)
    }

    @Test fun freeAndMaximumFeeAreAcceptedButOutOfRangeIsNot() {
        assertTrue(valid().copy(fee="0").errors().isEmpty())
        assertTrue(valid().copy(fee="100,000,000").errors().isEmpty())
        for (value in listOf("100000001", "-1", "1.5", "100,00", "100 000", "100원", "999999999999999999")) {
            assertTrue("Must reject $value", "fee" in valid().copy(fee=value).errors())
        }
    }

    @Test fun linkMustHaveAnHttpsHostAndNoEmbeddedCredentials() {
        for (value in listOf("https://", "http://example.org", "example.org", "https://name:secret@example.org", "https://exa mple.org")) {
            assertTrue("Must reject $value", "url" in valid().copy(url=value).errors())
        }
        assertTrue(valid().errors().isEmpty())
    }

    @Test fun durationAllowsOnlyWholeDaysWithinTheContractRange() {
        assertTrue(valid().copy(days="1").errors().isEmpty())
        assertTrue(valid().copy(days="90").errors().isEmpty())
        for (value in listOf("0", "91", "30.5", "30일", "")) {
            assertTrue("Must reject $value", "days" in valid().copy(days=value).errors())
        }
    }

    @Test fun textLimitsAreAppliedAfterTrimmingLikeTheServer() {
        assertTrue("sponsor" in valid().copy(sponsor=" 가 ").errors())
        assertTrue("body" in valid().copy(body="  설명  ").errors())
        assertTrue("title" in valid().copy(title="가".repeat(101)).errors())
        assertTrue("body" in valid().copy(body="가".repeat(1001)).errors())
        assertTrue(valid().copy(sponsor="가".repeat(80),title="가".repeat(100),body="가".repeat(1000)).errors().isEmpty())
    }
}
