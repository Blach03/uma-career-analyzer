// Wyciąga wynik z uma.moe/simulator/skills (Build optimizer) po kliknięciu "Plan skills".
// Claude wkleja to do javascript_tool; zwraca TABLICĘ krótkich tekstów (jeden długi tekst narzędzie ucina do 1000 znaków).
// Wiersz: "nazwa|SP|ocena|1 = w zestawie strony, 0 = poza zestawem". Pierwszy element: META|win|gain|n|wydane|budżet|courseId.
(() => {
  const num = s => parseFloat(String(s).replace(/,/g, "").replace("\u2212", "-"));
  const body = document.body.innerText;
  const g = re => (body.match(re) || [])[1] || "";
  const sp = body.match(/Buy (\d+) skills\s*\n\s*([\d,]+)\s*\n\s*\/\s*([\d,]+)/) || [];
  const rows = [...document.querySelectorAll("li")]
    .filter(r => /\bSP\b/.test(r.innerText) && /in the pick/.test(r.innerText))
    .map(r => {
      const t = r.innerText.split("\n").map(x => x.trim()).filter(Boolean);
      const i = t.indexOf("SP");
      const sc = num(t.find(x => /^[+\u2212-]\d/.test(x)));
      return [t[0], num(t[i - 1]), isNaN(sc) ? "" : sc, /not in the pick/.test(r.innerText) ? 0 : 1].join("|");
    });
  let cid = "";
  try { cid = JSON.parse(localStorage.getItem("uma.simulator.course")).courseId; } catch (e) {}
  const meta = ["META", g(/Optimizer win rate\s*\n?\s*([\d.]+%)/), g(/([+\u2212-][\d.]+ s) vs owned build/), sp[1] || "", sp[2] ? num(sp[2]) : "", sp[3] ? num(sp[3]) : "", cid].join("|");
  return [meta, ...rows];
})()
