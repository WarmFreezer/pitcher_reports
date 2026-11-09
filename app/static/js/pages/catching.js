// Catching reports: pick a time frame, tick the games and catchers to build,
// generate them all at once with a merged PDF alongside the individual ones.

const MIN_SPINNER_MS = 600;
const SLOW_SELECTION = 10;   // past this many catchers, warn before the wait

const picker = createSelectionPicker({ gamesUrl: '/api/catching/games', noun: 'catcher' });

// ── Report generation ────────────────────────────────────────────────────────

const reports = createReportCards({
    idField: 'catcher_id', nameField: 'catcher_name', requestIdKey: 'catcher_id',
    cardUrl: '/api/catching/catcher', exportUrl: '/api/catching/export', exportListKey: 'catchers',
    noun: 'catcher',
    fill: fillCatcherCard,
});

// The velocity slider filters the pitches he received; the color switch also offers framing value.
const FILTER_BAR_OPTIONS = { veloLabel: 'Pitch velocity', veloColorLabel: 'Pitch velocity' };

async function generateCatchingReports() {
    const { content_hashes, ids: catcherIds, target } = picker.selection();
    if (content_hashes.length === 0) {
        toast('Select at least one game.', 'error');
        return;
    }
    if (catcherIds.length === 0) {
        toast('Select at least one catcher.', 'error');
        return;
    }

    if (catcherIds.length > SLOW_SELECTION) {
        toast('This might take a minute…', 'info');
    }

    const run = { content_hashes, target };
    const payload = { catcher_ids: catcherIds, ...run };

    const reportOutput = document.querySelector('#report-output');
    const summaryArea = document.getElementById('catchingSummary');
    const filterArea = document.getElementById('chartFilters');
    const button = document.getElementById('generateBtn');
    const spinnerStart = Date.now();

    if (reportOutput) reportOutput.innerHTML = SPINNER_SVG;
    if (summaryArea) summaryArea.innerHTML = '';
    if (filterArea) { filterArea.hidden = true; filterArea.replaceChildren(); }
    if (button) button.disabled = true;

    reports.start(run);   // what a single card / the export is built from: the games + side
    updateDownloadLink(false);

    let reportCount = 0;

    try {
        const response = await fetch('/api/catching/report', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });

        const elapsed = Date.now() - spinnerStart;
        if (elapsed < MIN_SPINNER_MS) await new Promise(r => setTimeout(r, MIN_SPINNER_MS - elapsed));

        if (!response.ok) {
            const err = await response.json().catch(() => ({}));
            toast(err.error || 'Could not generate reports.', 'error');
            if (reportOutput) reportOutput.innerHTML = '';
            return;
        }

        if (reportOutput) reportOutput.innerHTML = '';

        // Server streams one NDJSON line per catcher as their card finishes, preceded by a
        // 'meta' line (what the filter bar is built from) and followed by 'done'.
        for await (const msg of readNdjson(response)) {
            if (msg.type === 'meta') {
                if (filterArea) {
                    reports.setFilterBar(createChartFilterBar(filterArea, msg, reports.handleFilterChange, FILTER_BAR_OPTIONS));
                }
            } else if (msg.type === 'report') {
                renderCatcherCard(msg);
                reportCount++;
            } else if (msg.type === 'done') {
                renderRunSummary({ ...msg, count: reportCount });
                if (reportCount) updateDownloadLink(true, '#client');
                if (msg.failed && msg.failed.length) {
                    toast(`${msg.failed.length} catcher(s) could not be generated.`, 'error');
                }
            }
        }

        if (reportCount === 0 && reportOutput) {
            reportOutput.innerHTML = '<p style="margin: 32px;">No reports generated.</p>';
        }
    } catch (error) {
        console.error('Error generating catching reports:', error);
        toast('Error generating reports: ' + error.message, 'error');
        if (reportOutput) reportOutput.innerHTML = '';
    } finally {
        if (button) button.disabled = false;
    }
}

function renderRunSummary(result) {
    const area = document.getElementById('catchingSummary');
    if (!area) return;

    const count = result.count ?? 0;
    const mergedButton = count
        ? `<button type="button" class="download-btn" id="downloadAllBtn">Download All (${count})</button>`
        : '';

    area.innerHTML = `
        <div class="bubble" style="display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;">
            <div>
                <h2>${count} Catcher Report${count === 1 ? '' : 's'}</h2>
                <p>${result.date_range}</p>
            </div>
            <div style="display: flex; gap: 12px; flex-wrap: wrap; align-items: center;">${mergedButton}</div>
        </div>`;

    document.getElementById('downloadAllBtn')?.addEventListener('click', () => reports.downloadAll());
}

// ── Cards ────────────────────────────────────────────────────────────────────

// The catcher-specific part of a card: the framing table and the two charts + pitch-type key.
// Runs for the first render and every refresh; a charts-only refresh has no table in it.
function fillCatcherCard(card, data) {
    const root = card.el;

    if (data.framing_table !== undefined) {
        root.querySelector('.framing-table').innerHTML =
            data.framing_table || '<p class="filter-note">No taken-pitch data in this range.</p>';
    }

    const heatMapContainer = root.querySelector('.catcher-heatmap');
    const locationContainer = root.querySelector('.catcher-pitch-location');
    if (data.figures) {
        if (!heatMapContainer.childElementCount) {
            heatMapContainer.appendChild(plotBlock('Notable', 'heat_map'));
            locationContainer.appendChild(plotBlock('Pitch Location', 'pitch_location'));
        }
        const slot = root.querySelector('.catcher-legend-slot');
        slot.replaceChildren();
        if (data.legend && data.legend.length && reports.getFilterBar()?.getChartPrefs().color_by === 'pitch_type') {
            slot.appendChild(pitchTypeLegend(data.legend));
        }
    } else if (!heatMapContainer.childElementCount) {
        for (const container of [heatMapContainer, locationContainer]) {
            const note = document.createElement('p');
            note.className = 'chart-unavailable';
            note.textContent = 'Not available on your plan';
            container.appendChild(note);
        }
    }
}

// Stamps one catcher's data into the hidden <template> and appends the clone
function renderCatcherCard(data) {
    const template = document.querySelector('#catcher-report-template');
    if (!template) {
        console.error('Template #catcher-report-template not found');
        return;
    }

    const clone = template.content.cloneNode(true);
    const el = clone.querySelector('.report-card');

    const downloadContainer = clone.querySelector('.download-container');
    const pdfButton = document.createElement('button');
    pdfButton.type = 'button';
    pdfButton.className = 'download-btn-small';
    pdfButton.innerHTML = `${_fileIcon()} Download PDF`;
    pdfButton.addEventListener('click', () => reports.download([data.catcher_id], pdfButton));
    downloadContainer.appendChild(pdfButton);

    reports.register(el, data);
    document.querySelector('#report-output')?.appendChild(clone);
}

// The navbar's download link.
window.downloadAllReports = () => reports.downloadAll();
