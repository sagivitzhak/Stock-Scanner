/* Starts the strong-buy scan: opens a pre-filled GitHub issue that triggers .github/workflows/strong.yml. */
window.requestStrongScan = () => window.open("https://github.com/sagivitzhak/Stock-Scanner/issues/new?title=" + encodeURIComponent("SCAN STRONG BUY") +
  "&body=" + encodeURIComponent("הפעלת סריקת המלצה חזקה לקנייה. ללחוץ Create, וה-issue ייסגר לבד בסיום."), "_blank", "noopener");
/* the button on the main page: start the scan and move to the results page, which waits for it */
document.querySelectorAll("[data-strong]").forEach(b => b.addEventListener("click", () => { requestStrongScan(); location.href = "strong.html?wait=" + Date.now(); }));
