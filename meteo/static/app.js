let cities = [];
let chart = null;

function getCSRFToken() {
    let cookieValue = null;
    const cookies = document.cookie.split(";");

    for (let c of cookies) {
        const cookie = c.trim();
        if (cookie.startsWith("csrftoken=")) {
            cookieValue = cookie.substring("csrftoken=".length);
        }
    }
    return cookieValue;
}

async function uploadCities() {
    const file = document.getElementById("csv").files[0];
    const status = document.getElementById("status");

    if (!file) {
        status.innerText = "Wybierz plik CSV.";
        return;
    }

    const form = new FormData();
    form.append("file", file);

    const res = await fetch("/upload_cities/", {
        method: "POST",
        body: form,
        headers: {
            "X-CSRFToken": getCSRFToken()
        }
    });
    const data = await res.json();

    cities = data.cities;
    const sel = document.getElementById("city");
    sel.innerHTML = "";

    cities.forEach(c => {
        let opt = document.createElement("option");
        opt.value = JSON.stringify(c);
        opt.innerText = `${c.name} (${c.lat},${c.lon})`;
        sel.appendChild(opt);
    });

    status.innerText = `Zaimportowano: ${cities.length} miast.`;
}

async function getForecast() {
    let c = JSON.parse(document.getElementById("city").value);
    let d = document.getElementById("date").value;

    const form = new FormData();
    form.append("id", c.id);
    form.append("name", c.name);
    form.append("lat", c.lat);
    form.append("lon", c.lon);
    form.append("date_str", d);

    // filters
    form.append("hour_from", document.getElementById("hour_from").value);
    form.append("hour_to", document.getElementById("hour_to").value);
    form.append("precip", document.getElementById("precip").value);
    form.append("wind_max", document.getElementById("wind_max").value);
    form.append("sort_by", document.getElementById("sort_by").value);

    const res = await fetch("/forecast/", {
        method: "POST",
        body: form,
        headers: {
            "X-CSRFToken": getCSRFToken()
        }
    });
    const data = await res.json();

    renderForecast(data);
}

function renderForecast(data) {
    // Baner OFFLINE / rate-limit
    const banner = document.getElementById("banner");
    const bannerText = document.getElementById("bannerText");
    if (data.meta && (data.meta.offline || data.meta.message)) {
        banner.style.display = "block";
        bannerText.innerText = data.meta.message || (data.meta.offline ? "Tryb offline." : "");
    } else {
        banner.style.display = "none";
        bannerText.innerText = "";
    }

    document.getElementById("summary").innerText =
        `Tmax: ${data.summary.t_max}°C — Tmin: ${data.summary.t_min}°C
         Opad: ${data.summary.prec_sum} mm — Wiatr max: ${data.summary.wind_max}`;

    const tbody = document.querySelector("#tbl tbody");
    tbody.innerHTML = "";

    data.records.forEach(r => {
        const tr = document.createElement("tr");
        tr.innerHTML = `
            <td>${r.dt.substring(11, 16)}</td>
            <td>${r.temp.toFixed(1)}</td>
            <td>${r.precip.toFixed(2)}</td>
            <td>${r.wind.toFixed(1)}</td>
        `;
        tbody.appendChild(tr);
    });

    const ctx = document.getElementById("chart");
    if (chart) chart.destroy();
    chart = new Chart(ctx, {
        type: "line",
        data: {
            labels: data.records.map(r => r.dt.substring(11,16)),
            datasets: [{
                label: "Temperatura",
                data: data.records.map(r => r.temp),
                borderWidth: 2,
                pointRadius: 3
            }]
        }
    });
}

function buildQuery() {
    let c = JSON.parse(document.getElementById("city").value);
    let d = document.getElementById("date").value;
    const params = new URLSearchParams();
    params.set("id", c.id);
    params.set("name", c.name);
    params.set("lat", c.lat);
    params.set("lon", c.lon);
    params.set("date_str", d);
    params.set("hour_from", document.getElementById("hour_from").value);
    params.set("hour_to", document.getElementById("hour_to").value);
    params.set("precip", document.getElementById("precip").value);
    params.set("wind_max", document.getElementById("wind_max").value);
    params.set("sort_by", document.getElementById("sort_by").value);
    return params.toString();
}

function exportCSV() {
    const q = buildQuery();
    window.location.href = `/export_csv/?${q}`;
}

function exportICS() {
    const q = buildQuery();
    window.location.href = `/export_ics/?${q}`;
}

async function saveChartPng() {
    const canvas = document.getElementById("chart");
    const dataURL = canvas.toDataURL("image/png");
    const form = new FormData();
    form.append("data_url", dataURL);
    const res = await fetch("/save_chart/", {
        method: "POST",
        body: form,
        headers: {
            "X-CSRFToken": getCSRFToken()
        }
    });
    const data = await res.json();
    if (data.ok) {
        alert("Zapisano: " + data.url);
    } else {
        alert("Błąd: " + data.error);
    }
}

async function exportPDF() {
    let c = JSON.parse(document.getElementById("city").value);
    let d = document.getElementById("date").value;
    const canvas = document.getElementById("chart");
    const dataURL = canvas.toDataURL("image/png");

    const form = new FormData();
    form.append("id", c.id);
    form.append("name", c.name);
    form.append("lat", c.lat);
    form.append("lon", c.lon);
    form.append("date_str", d);
    form.append("hour_from", document.getElementById("hour_from").value);
    form.append("hour_to", document.getElementById("hour_to").value);
    form.append("precip", document.getElementById("precip").value);
    form.append("wind_max", document.getElementById("wind_max").value);
    form.append("sort_by", document.getElementById("sort_by").value);
    form.append("chart_data_url", dataURL);

    const res = await fetch("/export_pdf/", {
        method: "POST",
        body: form,
        headers: {
            "X-CSRFToken": getCSRFToken()
        }
    });
    if (!res.ok) {
        const txt = await res.text();
        alert("Błąd generowania PDF: " + txt);
        return;
    }
    const blob = await res.blob();
    console.log(blob);
    const url = window.URL.createObjectURL(blob);
    const card = document.getElementById('pdfCard');
    const iframe = document.getElementById('pdfPreview');
    if (iframe) {
        iframe.src = url;
        if (card) card.style.display = 'block';
    }

    const a = document.createElement('a');
    a.href = url;
    a.download = `plan_dnia_${c.name}_${d}.pdf`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
}