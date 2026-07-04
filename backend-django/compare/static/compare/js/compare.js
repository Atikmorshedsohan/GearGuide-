// GearGuide compare picker logic.
// Bootstraps an Alpine.data() component so `x-data="compareApp()"` always finds
// the function, regardless of script-load order vs Alpine's own init.
//
// Initial device IDs come from `data-a-id` / `data-b-id` on the #compare-root
// element (set server-side in compare_picker.html), so this file contains zero
// Django template tags.

(function () {
    'use strict';

    function getCookie(name) {
        var v = '; ' + document.cookie;
        var parts = v.split('; ' + name + '=');
        if (parts.length === 2) return parts.pop().split(';').shift();
        return '';
    }

    // -------------------------------------------------------------------------
    // Verdict scoring
    //
    // For each spec row, decide which side wins ("a", "b", or "tie"). Specs the
    // model doesn't know how to score (e.g. "os") are flagged "informational"
    // and excluded from the tally. "differs: false" rows are always ties.
    //
    // The rule list is intentionally conservative: only score specs where
    // "bigger number is unambiguously better" is the right call. Anything we
    // don't recognise is treated as informational rather than guessed.
    // -------------------------------------------------------------------------
    var NUMERIC_BETTER = {
        battery_mah: 'higher',
        ram_gb: 'higher',
        storage_gb: 'higher',
        main_camera_mp: 'higher',
        telephoto_camera_mp: 'higher',
        ultrawide_camera_mp: 'higher',
        charging_w: 'higher',
        weight_g: 'lower',
        display: 'bigger',
    };
    var NEWER_BETTER = ['released_on'];

    // -------------------------------------------------------------------------
    // Spec → category bucketing. Used to group flat rows into the "Display /
    // Camera / Battery / Features / Price / Processor" cards rendered in the
    // new compare UI. Anything not listed falls into the generic "other" bucket
    // so we never silently drop a spec.
    // -------------------------------------------------------------------------
    var CATEGORY_MAP = [
        {
            id: 'display', label: 'Display',
            icon: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
            keys: ['display', 'display_type', 'refresh_rate_hz', 'peak_brightness_nits', 'screen_size_in', 'resolution'],
        },
        {
            id: 'camera', label: 'Camera',
            icon: '<path d="M4 7h3l2-2h6l2 2h3v12H4z"/><circle cx="12" cy="13" r="4"/>',
            keys: ['main_camera_mp', 'telephoto_camera_mp', 'ultrawide_camera_mp', 'front_camera_mp', 'video_4k'],
        },
        {
            id: 'battery', label: 'Battery',
            icon: '<rect x="2" y="7" width="18" height="10" rx="2"/><path d="M22 11v2"/>',
            keys: ['battery_mah', 'charging_w', 'wireless_charging'],
        },
        {
            id: 'processor', label: 'Processor',
            icon: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3"/>',
            keys: ['chipset', 'cpu', 'gpu'],
        },
        {
            id: 'memory', label: 'Memory',
            icon: '<rect x="3" y="6" width="18" height="12" rx="1"/><path d="M7 10v4M11 10v4M15 10v4"/>',
            keys: ['ram_gb', 'storage_gb'],
        },
        {
            id: 'price', label: 'Price',
            icon: '<path d="M20 12a8 8 0 1 1-8-8M20 12a8 8 0 1 0-8 8"/><path d="M16 8h-4a2 2 0 1 0 0 4h2a2 2 0 1 1 0 4h-4M12 6v2M12 16v2"/>',
            keys: ['price', 'price_usd', 'starting_price'],
        },
        {
            id: 'features', label: 'Features',
            icon: '<path d="M12 2l2.4 7.4H22l-6 4.6 2.3 7.4L12 17l-6.3 4.4 2.3-7.4-6-4.6h7.6z"/>',
            keys: ['os', 'weight_g', 'water_resistance', '5g', 'sim', 'fingerprint', 'colors', 'released_on'],
        },
    ];
    var OTHER_CATEGORY = {
        id: 'other', label: 'Other specs',
        icon: '<circle cx="12" cy="12" r="9"/><path d="M12 8v4l3 2"/>',
        keys: [],
    };

    function bucketByCategory(rows) {
        var buckets = {};
        CATEGORY_MAP.concat([OTHER_CATEGORY]).forEach(function (c) { buckets[c.id] = { meta: c, specs: [] }; });
        (rows || []).forEach(function (row) {
            var matched = null;
            for (var i = 0; i < CATEGORY_MAP.length; i++) {
                if (CATEGORY_MAP[i].keys.indexOf(row.key) !== -1) { matched = CATEGORY_MAP[i]; break; }
            }
            var id = matched ? matched.id : 'other';
            buckets[id].specs.push({
                key: row.key,
                label: row.key.replace(/_/g, ' '),
                a: row.a,
                b: row.b,
            });
        });
        return Object.keys(buckets)
            .map(function (id) { return buckets[id]; })
            .filter(function (b) { return b.specs.length > 0; })
            .map(function (b) {
                return {
                    id: b.meta.id,
                    label: b.meta.label,
                    icon: b.meta.icon,
                    specs: b.specs,
                };
            });
    }

    function pickFirstNumber(str) {
        // Extract the first numeric value from strings like "12/16", "256GB",
        // "5000 mAh", "200 MP", "1440 x 3120 pixels". Falls back to NaN.
        if (str == null) return NaN;
        var match = String(str).replace(/,/g, '').match(/-?\d+(\.\d+)?/);
        return match ? parseFloat(match[0]) : NaN;
    }

    function pickDisplayArea(str) {
        // For "1440 x 3120 pixels" or "6.1-inch Super Retina XDR" pick the
        // larger of width*height or the diagonal in inches.
        if (str == null) return NaN;
        var s = String(str);
        var dims = s.match(/(\d+)\s*[xX×]\s*(\d+)/);
        if (dims) return parseFloat(dims[1]) * parseFloat(dims[2]);
        var inch = s.match(/(\d+(\.\d+)?)\s*-?\s*inch/i);
        if (inch) return parseFloat(inch[1]);
        return NaN;
    }

    function scoreRow(row) {
        if (!row || !row.differs) return { winner: 'tie', informative: false };
        var key = row.key;
        var direction = NUMERIC_BETTER[key];

        if (direction) {
            var aN = key === 'display' ? pickDisplayArea(row.a) : pickFirstNumber(row.a);
            var bN = key === 'display' ? pickDisplayArea(row.b) : pickFirstNumber(row.b);
            if (isNaN(aN) || isNaN(bN)) {
                return { winner: 'tie', informative: true };
            }
            if (aN === bN) return { winner: 'tie', informative: false };
            var aWins = direction === 'higher' ? aN > bN : aN < bN;
            return { winner: aWins ? 'a' : 'b', informative: false };
        }

        if (NEWER_BETTER.indexOf(key) !== -1) {
            var aD = Date.parse(row.a);
            var bD = Date.parse(row.b);
            if (isNaN(aD) || isNaN(bD)) return { winner: 'tie', informative: true };
            if (aD === bD) return { winner: 'tie', informative: false };
            return { winner: aD > bD ? 'a' : 'b', informative: false };
        }

        return { winner: 'tie', informative: true };
    }

    function buildVerdict(result) {
        if (!result || !result.rows) return null;

        // Global tally across all rows
        var tally = { a: 0, b: 0, tie: 0, informative: 0 };
        var scored = 0;
        result.rows.forEach(function (row) {
            var s = scoreRow(row);
            if (s.informative) tally.informative += 1;
            if (s.winner === 'a') tally.a += 1;
            else if (s.winner === 'b') tally.b += 1;
            else tally.tie += 1;
            if (!s.informative && s.winner !== 'tie') scored += 1;
        });

        // Per-category winners (with their own score counts). The verdict emits
        // an array of {id, label, icon, winner, specs} for the spec cards.
        var categoryRows = bucketByCategory(result.rows);
        var categories = categoryRows.map(function (cat) {
            var wins = { a: 0, b: 0, tie: 0 };
            cat.specs.forEach(function (spec) {
                var row = { key: spec.key, a: spec.a, b: spec.b, differs: spec.a !== spec.b };
                var s = scoreRow(row);
                if (s.winner === 'a') wins.a += 1;
                else if (s.winner === 'b') wins.b += 1;
                else wins.tie += 1;
            });
            var winner;
            if (wins.a > wins.b) winner = 'a';
            else if (wins.b > wins.a) winner = 'b';
            else winner = 'tie';
            return { id: cat.id, label: cat.label, icon: cat.icon, specs: cat.specs, winner: winner };
        });

        var winner = 'tie';
        if (scored === 0) {
            winner = 'tie';
        } else if (tally.a > tally.b) {
            winner = 'a';
        } else if (tally.b > tally.a) {
            winner = 'b';
        }

        // Overall 0-10 scores. Half-points per decisive spec with a small
        // baseline so devices with all-ties still read around 5.0. Capped at
        // 9.9 so the bars visually compare.
        function scoreFor(side) {
            if (scored === 0) return 5.0;
            var share = tally[side] / scored;
            return Math.min(9.9, 5.0 + share * 5.0);
        }
        var aScore = scoreFor('a');
        var bScore = scoreFor('b');

        var aName = result.device_a && result.device_a.name;
        var bName = result.device_b && result.device_b.name;
        var headline;
        if (winner === 'tie') {
            headline = scored === 0
                ? 'Too close to call — most specs here are subjective.'
                : 'It\u2019s a draw — ' + aName + ' and ' + bName + ' each win on the same number of specs.';
        } else if (winner === 'a') {
            headline = aName + ' comes out ahead overall, leading on ' + tally.a + ' of ' + scored + ' scored specs.';
        } else {
            headline = bName + ' comes out ahead overall, leading on ' + tally.b + ' of ' + scored + ' scored specs.';
        }

        return {
            winner: winner,
            winnerLabel: winner === 'a' ? aName : winner === 'b' ? bName : 'It\u2019s a tie',
            headline: headline,
            tally: tally,
            scored: scored,
            categories: categories,
            a_score: aScore,
            b_score: bScore,
        };
    }

    window.GearGuide = window.GearGuide || {};
    window.GearGuide.buildVerdict = buildVerdict;

    function readInitialIds() {
        var root = document.getElementById('compare-root');
        if (!root) return { aId: null, bId: null };
        var rawA = root.getAttribute('data-a-id');
        var rawB = root.getAttribute('data-b-id');
        var aId = rawA && rawA.length ? parseInt(rawA, 10) : null;
        var bId = rawB && rawB.length ? parseInt(rawB, 10) : null;
        if (isNaN(aId)) aId = null;
        if (isNaN(bId)) bId = null;
        return { aId: aId, bId: bId };
    }

    // Read CSRF token from cookie first, then from a <meta> tag, so the
    // request works even when the cookie is httpOnly or missing.
    function getCsrfToken() {
        var cookie = getCookie('csrftoken');
        if (cookie) return cookie;
        var meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute('content') : '';
    }

    // Expose helpers for any non-Alpine consumers.
    window.getCookie = getCookie;

    function register() {
        if (!window.Alpine) {
            // Alpine not loaded yet — try again on the next tick.
            return window.requestAnimationFrame(register);
        }

        var initIds = readInitialIds();

        var factory = function () {
            return {
                aId: initIds.aId,
                bId: initIds.bId,
                loading: false,
                result: null,
                error: null,
                hint: '',
                verdict: null,

                init: function () {
                    if (this.aId && this.bId && this.aId !== this.bId) {
                        return this.compare();
                    }
                    return Promise.resolve();
                },

                compare: function () {
                    // Validate inputs; surface a helpful message instead of
                    // silently bailing out.
                    if (!this.aId || !this.bId) {
                        this.hint = 'Pick two devices above to compare.';
                        this.error = null;
                        return Promise.resolve();
                    }
                    if (Number(this.aId) === Number(this.bId)) {
                        this.hint = 'Pick two different devices.';
                        this.error = null;
                        return Promise.resolve();
                    }
                    this.hint = '';
                    this.error = null;
                    this.loading = true;

                    var self = this;
                    var payload = {
                        device_a_id: Number(self.aId),
                        device_b_id: Number(self.bId),
                    };

                    return fetch('/api/comparisons/diff/', {
                        method: 'POST',
                        credentials: 'same-origin',
                        headers: {
                            'Content-Type': 'application/json',
                            'Accept': 'application/json',
                            'X-CSRFToken': getCsrfToken(),
                        },
                        body: JSON.stringify(payload),
                    }).then(function (r) {
                        if (!r.ok) {
                            return r.text().then(function (txt) {
                                throw new Error('HTTP ' + r.status + ' — ' + (txt || r.statusText));
                            });
                        }
                        return r.json();
                    }).then(function (data) {
                        self.result = data;
                        self.verdict = window.GearGuide.buildVerdict(data);
                        var u = new URL(window.location);
                        u.searchParams.set('a', self.aId);
                        u.searchParams.set('b', self.bId);
                        window.history.replaceState(null, '', u);
                    }).catch(function (e) {
                        console.error('[compare] failed:', e);
                        self.error = 'Couldn\u2019t load the comparison. ' + ((e && e.message) || String(e));
                        self.result = null;
                        self.verdict = null;
                    }).then(function () {
                        self.loading = false;
                    });
                },

                swap: function () {
                    var tmp = this.aId;
                    this.aId = this.bId;
                    this.bId = tmp;
                    return this.compare();
                },

                reset: function () {
                    this.result = null;
                    this.verdict = null;
                    this.error = null;
                    this.hint = '';
                },

                getCookie: getCookie,
            };
        };

        window.Alpine.data('compareApp', factory);

        // Backward-compat global: a function that returns a fresh instance.
        // Useful for templates that wrote `x-data="compareApp()"` historically.
        window.compareApp = function () {
            return factory();
        };
    }

    // Listen for both events to handle Alpine that loaded before vs. after this script.
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', register);
    } else {
        register();
    }
    // Also kick on the next tick in case Alpine (deferred) is still parsing.
    window.setTimeout(register, 0);
    // Alpine 3 fires 'alpine:init' right before scanning the DOM. If we
    // register via that event, the component is guaranteed to be present.
    document.addEventListener('alpine:init', register);
    // Last-ditch: if Alpine never loads, give the user a visible error so
    // the broken-click behaviour doesn't look silent.
    window.setTimeout(function () {
        if (!window.Alpine) {
            var root = document.getElementById('compare-root');
            if (root) {
                var el = document.createElement('div');
                el.className = 'mt-4 rounded-md border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700';
                el.textContent = 'Page error: Alpine.js failed to load. Refresh the page or check your network.';
                root.appendChild(el);
            }
        }
    }, 4000);

    // Surface failures on the page so an empty click isn't silent.
    window.addEventListener('error', function (e) {
        var root = document.getElementById('compare-root');
        if (root && e && e.message) {
            console.error('[compare]', e.message);
        }
    });
})();
