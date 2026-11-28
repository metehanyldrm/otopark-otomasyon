// Code 128B SVG Barkod Üretici ve Ortak Yardımcılar (Çevrimdışı / Bağımlılıksız)

const CODE128_PATTERNS = [
  "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
  "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
  "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
  "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
  "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
  "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
  "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
  "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
  "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
  "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
  "114131", "311141", "411131", "211412", "211214", "211232", "2331112"
];

function createCode128Svg(text, options = {}) {
  const value = String(text || "").trim();
  if (!value) return "";

  const height = options.height || 64;
  const barWidth = options.barWidth || 2;
  const quietModules = 10;

  // Code 128B: ASCII 32..126 -> code = charCode - 32
  const codes = [104]; // Start B
  for (let i = 0; i < value.length; i++) {
    const ch = value.charCodeAt(i);
    if (ch < 32 || ch > 126) {
      throw new Error("Barkod yalnızca standart ASCII karakterler içerebilir.");
    }
    codes.push(ch - 32);
  }

  let checksum = codes[0];
  for (let i = 1; i < codes.length; i++) {
    checksum += codes[i] * i;
  }
  codes.push(checksum % 103);
  codes.push(106); // Stop

  const bars = [];
  let cursor = quietModules;

  for (const code of codes) {
    const pattern = CODE128_PATTERNS[code];
    for (let i = 0; i < pattern.length; i++) {
      const w = parseInt(pattern[i], 10);
      if (i % 2 === 0) {
        bars.push({ x: cursor * barWidth, width: w * barWidth });
      }
      cursor += w;
    }
  }

  const totalWidth = (cursor + quietModules) * barWidth;
  const rects = bars
    .map((b) => `<rect x="${b.x}" y="0" width="${b.width}" height="${height}" fill="#000000" />`)
    .join("");

  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${totalWidth} ${height}" width="100%" height="${height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Barkod ${escapeHtml(value)}">
    <rect x="0" y="0" width="${totalWidth}" height="${height}" fill="#ffffff" />
    ${rects}
  </svg>`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDateTimeTR(isoStr) {
  if (!isoStr) return "-";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString("tr-TR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
}

function formatDurationTR(minutes) {
  const m = Math.max(0, Number(minutes || 0));
  const hrs = Math.floor(m / 60);
  const rem = m % 60;
  if (hrs === 0) return `${rem} dk`;
  return `${hrs} sa ${rem} dk`;
}

function formatMoneyTR(amount, currency = "TL") {
  const num = Number(amount || 0);
  return `${num.toFixed(2).replace(".", ",")} ${currency}`;
}

function renderReceiptHtml(ticket, settings) {
  const parkName = escapeHtml(settings?.park_name || "MERKEZ OTOPARK");
  const currency = escapeHtml(settings?.currency || "TL");
  const footer = escapeHtml(
    settings?.receipt_footer || "Lütfen çıkışta barkodlu fişinizi görevliye okutunuz."
  );
  const barcodeSvg = createCode128Svg(ticket.barcode, { height: 68, barWidth: 2 });
  const isExited = ticket.status === "EXITED";

  return `
    <div class="receipt-paper">
      <div class="receipt-header">
        <div class="receipt-park-name">${parkName}</div>
        <div class="receipt-subtitle">${isExited ? "OTOPARK ÇIKIŞ FİŞİ" : "OTOPARK GİRİŞ FİŞİ"}</div>
      </div>

      <div class="receipt-divider"></div>

      <div class="receipt-plate-box">
        <div class="receipt-plate-label">ARAÇ PLAKASI</div>
        <div class="receipt-plate-value">${escapeHtml(ticket.plate)}</div>
      </div>

      <div class="receipt-meta">
        <div class="receipt-row">
          <span>Fiş No:</span>
          <strong>${escapeHtml(ticket.ticket_no)}</strong>
        </div>
        <div class="receipt-row">
          <span>Giriş:</span>
          <strong>${escapeHtml(formatDateTimeTR(ticket.entry_time))}</strong>
        </div>
        ${
          isExited
            ? `
        <div class="receipt-row">
          <span>Çıkış:</span>
          <strong>${escapeHtml(formatDateTimeTR(ticket.exit_time))}</strong>
        </div>
        <div class="receipt-row">
          <span>Süre:</span>
          <strong>${escapeHtml(formatDurationTR(ticket.duration_minutes))}</strong>
        </div>
        <div class="receipt-row receipt-total">
          <span>Ücret:</span>
          <strong>${escapeHtml(formatMoneyTR(ticket.fee_amount, currency))}</strong>
        </div>
        `
            : `
        <div class="receipt-row">
          <span>Tarife:</span>
          <strong>${escapeHtml(settings?.hourly_rate || "50")} ${currency}/saat${Number(settings?.free_minutes || 0) > 0 ? ` (İlk ${escapeHtml(settings.free_minutes)} dk ücretsiz)` : ""}</strong>
        </div>
        `
        }
        ${
          ticket.note
            ? `
        <div class="receipt-row">
          <span>Not:</span>
          <strong>${escapeHtml(ticket.note)}</strong>
        </div>
        `
            : ""
        }
      </div>

      <div class="receipt-divider"></div>

      <div class="receipt-barcode-wrap">
        <div class="receipt-barcode-svg">${barcodeSvg}</div>
        <div class="receipt-barcode-text">${escapeHtml(ticket.barcode)}</div>
      </div>

      <div class="receipt-divider"></div>

      <div class="receipt-footer">${footer}</div>
    </div>
  `;
}
