'use strict';
// UMD-сборка xlsx-viewer кладёт renderXlsx в window.default; даём понятное имя.
window.ITDXlsxViewer = window.default && typeof window.default.renderXlsx === 'function'
 ? window.default : null;
