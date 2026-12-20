(() => {
  "use strict";

  const REDIRECT_URI = `${window.location.origin}/callback`;
  const DEFAULT_PLAYLIST_URI = "spotify:playlist:3nHt0eHClQi5TXfNTMonAu";
  const DEFAULT_PLAYLIST_NAME = "Verdwenen uit de Top 2000 (2026)";
  const IS_ONLINE_HOST =
    window.location.protocol === "https:" ||
    (window.location.hostname !== "127.0.0.1" &&
      window.location.hostname !== "localhost" &&
      !window.location.hostname.startsWith("192.168.") &&
      !window.location.hostname.startsWith("10."));
  const SPOTIFY_SCOPES = [
    "streaming",
    "user-read-email",
    "user-read-private",
    "user-read-playback-state",
    "user-modify-playback-state",
    "playlist-read-private",
    "playlist-read-collaborative",
  ].join(" ");

  const state = {
    listening: false,
    mode: "radio",
    newsStage: "",
    streamStatus: "connecting",
    stationName: "NPO Radio 2",
    config: {},
    history: [],
    ws: null,

    // Audio / crossfade
    radioVolumeTarget: 0.85,
    spotifyVolumeTarget: 0.8,
    sonosVolume: 25,
    currentRadioVol: 0,
    currentSpotifyVol: 0,
    fadeDelayTimer: null,
    fadeRafId: null,

    // Now Playing
    radioNowPlaying: { title: "", artist: "", artwork_url: "", top2000_peak: null },
    sonosNowPlaying: { title: "", artist: "", artwork_url: "", top2000_peak: null },
    browserSpotifyNowPlaying: { title: "", artist: "", artwork_url: "", top2000_peak: null },
    lastDisplayedCoverUrl: "",

    // Spotify Web Playback SDK
    sdkReady: false,
    spotifyPlayer: null,
    spotifyDeviceId: null,
    spotifyStatus: "disconnected", // "disconnected" | "connecting" | "ready" | "error"
    spotifyErrorMessage: "",
    spotifyModalTargetSub: "playlist",
    spotifyStartedPlaylistUri: null,
    spotifyPlaylists: [],
    spotifyUserName: "",
    lastSpotifyTrackUri: "",
    lastSpotifyPositionMs: 0,

    // Sonos / Chromecast / Output
    outputMode: "browser", // "browser" | "sonos" | "chromecast"
    sonosActive: false,
    sonosSpeakers: [],
    sonosFavorites: [],
    sonosLanIp: "",
    sonosScannedOnce: false,
    isScanningSonos: false,

    chromecastActive: false,
    chromecastDevices: [],
    chromecastVolume: 50,
    chromecastScannedOnce: false,
    isScanningChromecast: false,
    spotifyConnectDevices: [],

    // Instellingen B sub-page
    activeOptSub: null, // null | "playlist" | "speaker" | "timing" | "detector" | "logbook"

    // Top 2000 (2026) Lijst 3
    t2kTracks: [],
    t2kLoaded: false,
    t2kTab: "now", // "now" | "pick" | "top10" | "risers" | "new" | "fallers"
    t2kDay: 31,
    t2kHour: new Date().getHours(),
    t2kIsLiveEdition: false,
    t2kSearchOpen: false,
    t2kSearchQuery: "",

    // Setup C
    setupStep: 0,
  };

  const el = {
    localhostBanner: document.getElementById("localhostBanner"),
    btnRedirectLoopback: document.getElementById("btnRedirectLoopback"),

    // Main Player
    btnSegRadio: document.getElementById("btnSegRadio"),
    segRadioLabel: document.getElementById("segRadioLabel"),
    btnSegSpotify: document.getElementById("btnSegSpotify"),
    eqRadio: document.getElementById("eqRadio"),
    eqSpotify: document.getElementById("eqSpotify"),
    modeSubtitle: document.getElementById("modeSubtitle"),
    heroCover: document.getElementById("heroCover"),
    heroTitle: document.getElementById("heroTitle"),
    heroArtist: document.getElementById("heroArtist"),
    top2000Strip: document.getElementById("top2000Strip"),
    t2kBest: document.getElementById("t2kBest"),
    t2kPeakYear: document.getElementById("t2kPeakYear"),
    t2kCol3Lbl: document.getElementById("t2kCol3Lbl"),
    t2kCol3Val: document.getElementById("t2kCol3Val"),
    btnPrevTrack: document.getElementById("btnPrevTrack"),
    btnStartStop: document.getElementById("btnStartStop"),
    iconPlay: document.getElementById("iconPlay"),
    iconPause: document.getElementById("iconPause"),
    btnNextTrack: document.getElementById("btnNextTrack"),
    btnOpenTop2000: document.getElementById("btnOpenTop2000"),
    volMain: document.getElementById("volMain"),
    volMainVal: document.getElementById("volMainVal"),
    btnOpenSpeakers: document.getElementById("btnOpenSpeakers"),
    connectLiveDot: document.getElementById("connectLiveDot"),
    connectLabel: document.getElementById("connectLabel"),
    connectDeviceName: document.getElementById("connectDeviceName"),
    btnOpenOptions: document.getElementById("btnOpenOptions"),
    spotifyNoticeCard: document.getElementById("spotifyNoticeCard"),
    spotifyNoticeTitle: document.getElementById("spotifyNoticeTitle"),
    spotifyNoticeDesc: document.getElementById("spotifyNoticeDesc"),
    btnSpotifyNoticeAction: document.getElementById("btnSpotifyNoticeAction"),
    commercialSuggestCard: document.getElementById("commercialSuggestCard"),
    btnAcceptCommercialSuggest: document.getElementById("btnAcceptCommercialSuggest"),
    btnDismissCommercialSuggest: document.getElementById("btnDismissCommercialSuggest"),
    secondaryRadioLine: document.getElementById("secondaryRadioLine"),

    // Action Modal (Spotify not ready)
    spotifyModalBackdrop: document.getElementById("spotifyModalBackdrop"),
    spotifyModalTitle: document.getElementById("spotifyModalTitle"),
    spotifyModalDesc: document.getElementById("spotifyModalDesc"),
    spotifyModalSteps: document.getElementById("spotifyModalSteps"),
    btnSpotifyModalClose: document.getElementById("btnSpotifyModalClose"),
    btnSpotifyModalGo: document.getElementById("btnSpotifyModalGo"),

    // Speaker Sheet
    speakerSheetBackdrop: document.getElementById("speakerSheetBackdrop"),
    speakerQuickList: document.getElementById("speakerQuickList"),
    btnQuickScanSpeakers: document.getElementById("btnQuickScanSpeakers"),
    btnSheetOpenOptions: document.getElementById("btnSheetOpenOptions"),

    // Top 2000 van 2026 Overlay
    top2000Overlay: document.getElementById("top2000Overlay"),
    btnCloseTop2000: document.getElementById("btnCloseTop2000"),
    t2kHeaderSub: document.getElementById("t2kHeaderSub"),
    btnToggleT2kSearch: document.getElementById("btnToggleT2kSearch"),
    t2kSearchWrap: document.getElementById("t2kSearchWrap"),
    t2kSearchInput: document.getElementById("t2kSearchInput"),
    t2kFilterRow: document.getElementById("t2kFilterRow"),
    t2kPickHourPanel: document.getElementById("t2kPickHourPanel"),
    t2kDayRow: document.getElementById("t2kDayRow"),
    t2kHourRow: document.getElementById("t2kHourRow"),
    t2kListContainer: document.getElementById("t2kListContainer"),

    // Instellingen B Overlay
    optionsOverlay: document.getElementById("optionsOverlay"),
    btnOptionsBack: document.getElementById("btnOptionsBack"),
    optionsPageTitle: document.getElementById("optionsPageTitle"),
    optionsPageSub: document.getElementById("optionsPageSub"),
    optMainPage: document.getElementById("optMainPage"),
    optSubPlaylist: document.getElementById("optSubPlaylist"),
    optSubSpeaker: document.getElementById("optSubSpeaker"),
    optSubTiming: document.getElementById("optSubTiming"),
    optSubDetector: document.getElementById("optSubDetector"),
    optSubLogbook: document.getElementById("optSubLogbook"),

    navOptPlaylist: document.getElementById("navOptPlaylist"),
    navOptSpeaker: document.getElementById("navOptSpeaker"),
    navOptTiming: document.getElementById("navOptTiming"),
    navOptDetector: document.getElementById("navOptDetector"),
    navOptLogbook: document.getElementById("navOptLogbook"),
    btnReopenSetup: document.getElementById("btnReopenSetup"),

    sumPlaylistLabel: document.getElementById("sumPlaylistLabel"),
    sumSpeakerLabel: document.getElementById("sumSpeakerLabel"),
    sumTimingLabel: document.getElementById("sumTimingLabel"),
    sumDetectorLabel: document.getElementById("sumDetectorLabel"),
    sumLogbookLabel: document.getElementById("sumLogbookLabel"),

    streamPill: document.getElementById("streamPill"),
    bufferPill: document.getElementById("bufferPill"),
    spotifyPill: document.getElementById("spotifyPill"),
    sonosPill: document.getElementById("sonosPill"),
    chromecastPill: document.getElementById("chromecastPill"),

    spotifyCard: document.getElementById("spotifyCard"),
    sonosCard: document.getElementById("sonosCard"),
    sonosFavoritesCard: document.getElementById("sonosFavoritesCard"),
    chromecastCard: document.getElementById("chromecastCard"),
    btnScanSonos: document.getElementById("btnScanSonos"),
    sonosSpeakerSelect: document.getElementById("sonosSpeakerSelect"),
    sonosFavoriteSelect: document.getElementById("sonosFavoriteSelect"),
    btnRefreshSonosFavs: document.getElementById("btnRefreshSonosFavs"),
    btnScanChromecast: document.getElementById("btnScanChromecast"),
    chromecastDeviceSelect: document.getElementById("chromecastDeviceSelect"),
    chromecastManualIp: document.getElementById("chromecastManualIp"),
    btnProbeChromecastIp: document.getElementById("btnProbeChromecastIp"),
    chromecastSpotifyDevSelect: document.getElementById("chromecastSpotifyDevSelect"),
    btnRefreshCastSpotifyDevs: document.getElementById("btnRefreshCastSpotifyDevs"),
    btnOptPickBrowser: document.getElementById("btnOptPickBrowser"),
    btnOptPickSonos: document.getElementById("btnOptPickSonos"),
    btnOptPickChromecast: document.getElementById("btnOptPickChromecast"),
    chkSonosDelayed: document.getElementById("chkSonosDelayed"),
    sonosLanHint: document.getElementById("sonosLanHint"),

    chkSkipNews: document.getElementById("chkSkipNews"),
    chkResumeTrack: document.getElementById("chkResumeTrack"),
    safetyMinutesSlider: document.getElementById("safetyMinutesSlider"),
    safetyMinutesVal: document.getElementById("safetyMinutesVal"),
    volRadio: document.getElementById("volRadio"),
    volRadioVal: document.getElementById("volRadioVal"),
    volSpotify: document.getElementById("volSpotify"),
    volSpotifyVal: document.getElementById("volSpotifyVal"),
    audioLevelBar: document.getElementById("audioLevelBar"),

    btnSimIntro: document.getElementById("btnSimIntro"),
    btnSimOutro: document.getElementById("btnSimOutro"),
    introScorePct: document.getElementById("introScorePct"),
    outroScorePct: document.getElementById("outroScorePct"),
    introBar: document.getElementById("introBar"),
    outroBar: document.getElementById("outroBar"),
    introThreshMarker: document.getElementById("introThreshMarker"),
    outroThreshMarker: document.getElementById("outroThreshMarker"),
    introMatchName: document.getElementById("introMatchName"),
    outroMatchName: document.getElementById("outroMatchName"),
    scoreChart: document.getElementById("scoreChart"),
    introThreshold: document.getElementById("introThreshold"),
    introThresholdVal: document.getElementById("introThresholdVal"),
    outroThreshold: document.getElementById("outroThreshold"),
    outroThresholdVal: document.getElementById("outroThresholdVal"),

    btnSpotifyHelp: document.getElementById("btnSpotifyHelp"),
    chkStepHost: document.getElementById("chkStepHost"),
    chkStepClientId: document.getElementById("chkStepClientId"),
    chkStepLogin: document.getElementById("chkStepLogin"),
    chkStepSdk: document.getElementById("chkStepSdk"),
    spotifyErrorBox: document.getElementById("spotifyErrorBox"),
    redirectUriText: document.getElementById("redirectUriText"),
    spotifySetupBox: document.getElementById("spotifySetupBox"),
    spotifyConnectedBox: document.getElementById("spotifyConnectedBox"),
    spotifyClientId: document.getElementById("spotifyClientId"),
    btnSaveClientId: document.getElementById("btnSaveClientId"),
    btnSpotifyLogin: document.getElementById("btnSpotifyLogin"),
    spotifyGuide: document.getElementById("spotifyGuide"),
    btnCopyRedirect: document.getElementById("btnCopyRedirect"),
    spotifyUserLabel: document.getElementById("spotifyUserLabel"),
    btnTestSpotify: document.getElementById("btnTestSpotify"),
    btnSpotifyLogout: document.getElementById("btnSpotifyLogout"),
    playlistSelect: document.getElementById("playlistSelect"),
    btnRefreshPlaylists: document.getElementById("btnRefreshPlaylists"),
    playlistUrlInput: document.getElementById("playlistUrlInput"),
    btnUsePlaylistUrl: document.getElementById("btnUsePlaylistUrl"),

    btnReloadJingles: document.getElementById("btnReloadJingles"),
    delaySeconds: document.getElementById("delaySeconds"),
    crossfadeSeconds: document.getElementById("crossfadeSeconds"),
    btnSaveSettings: document.getElementById("btnSaveSettings"),
    introCount: document.getElementById("introCount"),
    outroCount: document.getElementById("outroCount"),
    introList: document.getElementById("introList"),
    outroList: document.getElementById("outroList"),
    jingleErrors: document.getElementById("jingleErrors"),

    statBlocks: document.getElementById("statBlocks"),
    statTime: document.getElementById("statTime"),
    eventLog: document.getElementById("eventLog"),
    radioAudio: document.getElementById("radioAudio"),

    // Setup C Overlay
    setupOverlay: document.getElementById("setupOverlay"),
    setupDots: document.getElementById("setupDots"),
    btnSetupSkip: document.getElementById("btnSetupSkip"),
    setupStep0: document.getElementById("setupStep0"),
    setupStep1: document.getElementById("setupStep1"),
    setupStep2: document.getElementById("setupStep2"),
    setupStep3: document.getElementById("setupStep3"),
    setupCardSonos: document.getElementById("setupCardSonos"),
    setupCardChromecast: document.getElementById("setupCardChromecast"),
    setupCardBrowser: document.getElementById("setupCardBrowser"),
    setupMusicHint: document.getElementById("setupMusicHint"),
    btnSetupOpenMusicConfig: document.getElementById("btnSetupOpenMusicConfig"),
    setupChkSkipNews: document.getElementById("setupChkSkipNews"),
    setupChkResumeTrack: document.getElementById("setupChkResumeTrack"),
    setupSafetySlider: document.getElementById("setupSafetySlider"),
    setupSafetyVal: document.getElementById("setupSafetyVal"),
    btnSetupPrev: document.getElementById("btnSetupPrev"),
    btnSetupNext: document.getElementById("btnSetupNext"),
  };

  // ---------- Helpers ----------
  function isActivePlayback() {
    if (state.outputMode === "sonos") return state.sonosActive;
    if (state.outputMode === "chromecast") return state.chromecastActive;
    return state.listening;
  }

  function isRadioMode() {
    return state.mode === "radio";
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.round(sec || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return `${m}m ${String(rem).padStart(2, "0")}s`;
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function apiPost(url, body = {}) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      const txt = await resp.text();
      throw new Error(txt || resp.statusText);
    }
    return resp.json();
  }

  function parseSpotifyPlaylistUri(input) {
    const raw = (input || "").trim();
    if (!raw) return null;
    if (raw.startsWith("spotify:playlist:")) return raw;
    const match = raw.match(/playlist\/([a-zA-Z0-9]+)/);
    if (match) return `spotify:playlist:${match[1]}`;
    return null;
  }

  function upgradeSpotifyArt(url) {
    const u = (url || "").trim();
    if (!u) return "";
    if (u.includes("ab67616d00001e02")) return u.replace("ab67616d00001e02", "ab67616d0000b273");
    if (u.includes("ab67616d00004851")) return u.replace("ab67616d00004851", "ab67616d0000b273");
    return u;
  }

  function dayLabelNl(day) {
    const map = { 25: "vr 25 dec", 26: "za 26 dec", 27: "zo 27 dec", 28: "ma 28 dec", 29: "di 29 dec", 30: "wo 30 dec", 31: "do 31 dec" };
    return map[day] || `${day} dec`;
  }

  function syncSafetyMinEcho(val) {
    const clean = Number(val || 8);
    const label = `${clean % 1 === 0 ? clean.toFixed(0) : clean.toFixed(1)} min / blok`;
    el.safetyMinutesSlider.value = String(clean);
    el.safetyMinutesVal.textContent = label;
    el.setupSafetySlider.value = String(clean);
    el.setupSafetyVal.textContent = label;
    document.querySelectorAll(".failsafeMinEcho").forEach((node) => {
      node.textContent = clean % 1 === 0 ? clean.toFixed(0) : clean.toFixed(1);
    });
    updateSettingsSummaries();
  }

  // Ambient glow extraction from album cover
  function updateAmbientGlowFromCover() {
    const base = isRadioMode() ? [227, 6, 19] : [29, 185, 84];
    let r = base[0], g = base[1], b = base[2];
    try {
      const img = el.heroCover;
      if (img && img.complete && img.naturalWidth > 0) {
        const c = document.createElement("canvas");
        c.width = 16;
        c.height = 16;
        const ctx = c.getContext("2d", { willReadFrequently: true });
        if (ctx) {
          ctx.drawImage(img, 0, 0, 16, 16);
          const data = ctx.getImageData(0, 0, 16, 16).data;
          let rSum = 0, gSum = 0, bSum = 0, wSum = 0;
          for (let i = 0; i < data.length; i += 4) {
            const pr = data[i], pg = data[i + 1], pb = data[i + 2];
            const maxC = Math.max(pr, pg, pb), minC = Math.min(pr, pg, pb);
            if (maxC < 40 || minC > 225) continue;
            const sat = maxC > 0 ? (maxC - minC) / maxC : 0;
            const w = 0.25 + sat * sat * 2.5;
            rSum += pr * w; gSum += pg * w; bSum += pb * w; wSum += w;
          }
          if (wSum > 0) {
            r = Math.round((rSum / wSum) * 0.72 + base[0] * 0.28);
            g = Math.round((gSum / wSum) * 0.72 + base[1] * 0.28);
            b = Math.round((bSum / wSum) * 0.72 + base[2] * 0.28);
          }
        }
      }
    } catch (_) {}
    document.documentElement.style.setProperty("--ambient-rgb", `${r}, ${g}, ${b}`);
  }

  el.heroCover.addEventListener("load", updateAmbientGlowFromCover);
  el.heroCover.addEventListener("error", () => {
    if (!el.heroCover.src.includes("/static/logo.png")) el.heroCover.src = "/static/logo.png?v=8";
  });

  // ---------- Loopback Check ----------
  if (el.redirectUriText) el.redirectUriText.textContent = REDIRECT_URI;
  if (window.location.hostname === "localhost") {
    el.localhostBanner.classList.remove("hidden");
    el.btnRedirectLoopback.addEventListener("click", () => {
      const port = window.location.port || "8000";
      window.location.href = `http://127.0.0.1:${port}${window.location.pathname}${window.location.search}`;
    });
  }

  // ---------- Spotify PKCE OAuth ----------
  function generateRandomString(length) {
    const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~";
    const arr = new Uint8Array(length);
    crypto.getRandomValues(arr);
    return Array.from(arr, (b) => chars[b % chars.length]).join("");
  }

  async function sha256Base64Url(plain) {
    const data = new TextEncoder().encode(plain);
    const digest = await crypto.subtle.digest("SHA-256", data);
    const bytes = new Uint8Array(digest);
    let str = "";
    for (const b of bytes) str += String.fromCharCode(b);
    return btoa(str).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function getClientId() {
    return (
      (state.config.spotify_client_id || "").trim() ||
      (el.spotifyClientId.value || "").trim() ||
      (localStorage.getItem("sp_client_id") || "").trim()
    );
  }

  async function startSpotifyLogin() {
    if (window.location.hostname === "localhost") {
      alert("Open deze pagina eerst via http://127.0.0.1:8000 (klik op de gele knop bovenaan) voordat je met Spotify inlogt.");
      return;
    }
    const clientId = getClientId();
    if (!clientId) {
      alert("Vul eerst je Spotify Client ID in en klik op Opslaan.");
      el.spotifyGuide.open = true;
      return;
    }
    localStorage.setItem("sp_client_id", clientId);
    await apiPost("/api/config", { spotify_client_id: clientId });

    const verifier = generateRandomString(64);
    const challenge = await sha256Base64Url(verifier);
    localStorage.setItem("sp_code_verifier", verifier);

    const params = new URLSearchParams({
      client_id: clientId,
      response_type: "code",
      redirect_uri: REDIRECT_URI,
      scope: SPOTIFY_SCOPES,
      code_challenge_method: "S256",
      code_challenge: challenge,
    });
    window.location.href = `https://accounts.spotify.com/authorize?${params.toString()}`;
  }

  async function handleSpotifyCallbackIfPresent() {
    const params = new URLSearchParams(window.location.search);
    const error = params.get("error");
    const code = params.get("code");
    if (error) {
      alert(`Spotify inloggen geannuleerd of mislukt: ${error}`);
      window.history.replaceState({}, "", "/");
      return;
    }
    if (!code) return;

    const clientId = localStorage.getItem("sp_client_id") || getClientId();
    const verifier = localStorage.getItem("sp_code_verifier");
    if (!clientId || !verifier) {
      window.history.replaceState({}, "", "/");
      return;
    }

    const body = new URLSearchParams({
      client_id: clientId,
      grant_type: "authorization_code",
      code,
      redirect_uri: REDIRECT_URI,
      code_verifier: verifier,
    });
    const resp = await fetch("https://accounts.spotify.com/api/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    });
    if (!resp.ok) {
      alert(`Kon Spotify-token niet ophalen: ${await resp.text()}`);
      window.history.replaceState({}, "", "/");
      return;
    }
    saveTokens(await resp.json());
    localStorage.removeItem("sp_code_verifier");
    window.history.replaceState({}, "", "/");
  }

  function saveTokens(data) {
    if (data.access_token) localStorage.setItem("sp_access_token", data.access_token);
    if (data.refresh_token) localStorage.setItem("sp_refresh_token", data.refresh_token);
    if (data.expires_in) localStorage.setItem("sp_expires_at", String(Date.now() + data.expires_in * 1000));
  }

  function clearTokens() {
    localStorage.removeItem("sp_access_token");
    localStorage.removeItem("sp_refresh_token");
    localStorage.removeItem("sp_expires_at");
  }

  let tokenRefreshPromise = null;
  let spotifyInitPromise = null;
  let bootConfigLoaded = false;

  async function getValidAccessToken() {
    const accessToken = localStorage.getItem("sp_access_token");
    const expiresAt = Number(localStorage.getItem("sp_expires_at") || "0");
    if (accessToken && Date.now() < expiresAt - 90_000) return accessToken;

    if (tokenRefreshPromise) return tokenRefreshPromise;

    const refreshToken = localStorage.getItem("sp_refresh_token");
    const clientId = getClientId();
    if (!refreshToken || !clientId) return null;

    tokenRefreshPromise = (async () => {
      try {
        const resp = await fetch("https://accounts.spotify.com/api/token", {
          method: "POST",
          headers: { "Content-Type": "application/x-www-form-urlencoded" },
          body: new URLSearchParams({
            client_id: clientId,
            grant_type: "refresh_token",
            refresh_token: refreshToken,
          }),
        });
        if (!resp.ok) {
          // Only wipe tokens if Spotify explicitly rejected the refresh token (400/401)
          if (resp.status === 400 || resp.status === 401) {
            clearTokens();
            updateSpotifyUiDisconnected();
          }
          return null;
        }
        const data = await resp.json();
        saveTokens(data);
        return data.access_token;
      } catch (_) {
        // Temporary network hiccup on wake/reopen: keep tokens intact
        return null;
      }
    })().finally(() => {
      tokenRefreshPromise = null;
    });

    return tokenRefreshPromise;
  }

  async function spotifyApi(endpoint, options = {}) {
    const token = await getValidAccessToken();
    if (!token) throw new Error("Niet ingelogd bij Spotify");
    const resp = await fetch(`https://api.spotify.com/v1${endpoint}`, {
      ...options,
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
    });
    if (resp.status === 204) return null;
    if (!resp.ok) {
      const txt = await resp.text();
      const err = new Error(`Spotify API (${resp.status}): ${txt}`);
      err.status = resp.status;
      err.body = txt;
      throw err;
    }
    return resp.json();
  }

  function hasSpotifyTokens() {
    return Boolean(localStorage.getItem("sp_access_token") || localStorage.getItem("sp_refresh_token"));
  }

  function setCheckStep(li, mode, dotText) {
    if (!li) return;
    li.classList.remove("ok", "warn");
    if (mode === "ok") li.classList.add("ok");
    else if (mode === "warn") li.classList.add("warn");
    const dot = li.querySelector(".chk-dot");
    if (dot) dot.textContent = dotText;
  }

  function renderSpotifyReadinessUi() {
    const hostOk = window.location.hostname !== "localhost";
    const hasCid = Boolean(getClientId());
    const loggedIn = hasSpotifyTokens();
    const sdkReady = Boolean(state.spotifyDeviceId);

    setCheckStep(el.chkStepHost, hostOk ? "ok" : "warn", hostOk ? "✓" : "!");
    setCheckStep(el.chkStepClientId, hasCid ? "ok" : "", hasCid ? "✓" : "2");
    setCheckStep(el.chkStepLogin, loggedIn ? "ok" : "", loggedIn ? "✓" : "3");
    if (sdkReady) {
      setCheckStep(el.chkStepSdk, "ok", "✓");
    } else if (state.spotifyStatus === "error") {
      setCheckStep(el.chkStepSdk, "warn", "!");
    } else if (loggedIn) {
      setCheckStep(el.chkStepSdk, "warn", "…");
    } else {
      setCheckStep(el.chkStepSdk, "", "4");
    }

    if (el.spotifyErrorBox) {
      if (state.spotifyErrorMessage) {
        el.spotifyErrorBox.textContent = state.spotifyErrorMessage;
        el.spotifyErrorBox.classList.remove("hidden");
      } else {
        el.spotifyErrorBox.classList.add("hidden");
      }
    }

    if (!el.spotifyNoticeCard) return;
    el.spotifyNoticeCard.classList.remove("is-error");

    if (state.outputMode === "sonos") {
      const hasSpeaker = Boolean(state.config.sonos_speaker_ip);
      const hasFav = Boolean(state.config.sonos_favorite_title);
      if (hasSpeaker && hasFav) {
        el.spotifyNoticeCard.classList.add("hidden");
        return;
      }
      el.spotifyNoticeCard.classList.remove("hidden");
      if (!hasSpeaker) {
        el.spotifyNoticeTitle.textContent = "Kies eerst een Sonos-kamer";
        el.spotifyNoticeDesc.textContent = "De Spotify-app hoeft niet open te staan. Kies je Sonos-box in Instellingen.";
        el.btnSpotifyNoticeAction.textContent = "Kies Sonos →";
        el.btnSpotifyNoticeAction.dataset.targetSub = "speaker";
      } else {
        el.spotifyNoticeTitle.textContent = "Kies een Sonos Favoriet voor Spotify";
        el.spotifyNoticeDesc.textContent = "Zet je Spotify-lijst in de Sonos-app bij Sonos Favorieten en selecteer hem hier.";
        el.btnSpotifyNoticeAction.textContent = "Kies lijst →";
        el.btnSpotifyNoticeAction.dataset.targetSub = "playlist";
      }
      return;
    }

    if (state.outputMode === "chromecast") {
      const hasCast = Boolean(state.config.chromecast_ip);
      const loggedIn = hasSpotifyTokens();
      if (hasCast && loggedIn) {
        el.spotifyNoticeCard.classList.add("hidden");
        return;
      }
      el.spotifyNoticeCard.classList.remove("hidden");
      if (!hasCast) {
        el.spotifyNoticeTitle.textContent = "Kies eerst een Chromecast";
        el.spotifyNoticeDesc.textContent = "Zoek je Chromecast of Google Nest op Wi-Fi in Instellingen.";
        el.btnSpotifyNoticeAction.textContent = "Kies Cast →";
        el.btnSpotifyNoticeAction.dataset.targetSub = "speaker";
      } else {
        el.spotifyNoticeTitle.textContent = "Koppel Spotify Connect voor reclame";
        el.spotifyNoticeDesc.textContent = "Radio 2 speelt direct via Google Cast. Log 1× in met Spotify Premium voor muziek tijdens reclame.";
        el.btnSpotifyNoticeAction.textContent = "Koppel →";
        el.btnSpotifyNoticeAction.dataset.targetSub = "playlist";
      }
      return;
    }

    // Browser mode
    if (sdkReady) {
      el.spotifyNoticeCard.classList.add("hidden");
      return;
    }
    el.spotifyNoticeCard.classList.remove("hidden");
    if (!hostOk) {
      el.spotifyNoticeCard.classList.add("is-error");
      el.spotifyNoticeTitle.textContent = "Open via 127.0.0.1 voor Spotify";
      el.spotifyNoticeDesc.textContent = "Spotify werkt niet op localhost. Klik op de knop bovenaan of open http://127.0.0.1:8000.";
      el.btnSpotifyNoticeAction.textContent = "Open 127.0.0.1";
      el.btnSpotifyNoticeAction.dataset.targetSub = "loopback";
    } else if (state.spotifyStatus === "error") {
      el.spotifyNoticeCard.classList.add("is-error");
      el.spotifyNoticeTitle.textContent = "Spotify-koppeling heeft aandacht nodig";
      el.spotifyNoticeDesc.textContent = state.spotifyErrorMessage || "Controleer je Spotify Premium-koppeling in Instellingen.";
      el.btnSpotifyNoticeAction.textContent = "Bekijk →";
      el.btnSpotifyNoticeAction.dataset.targetSub = "playlist";
    } else if (state.spotifyStatus === "connecting") {
      el.spotifyNoticeTitle.textContent = "Spotify browser-speler verbinden...";
      el.spotifyNoticeDesc.textContent = "Een paar seconden geduld — zodra hij klaar is kun je direct afspelen.";
      el.btnSpotifyNoticeAction.textContent = "Status →";
      el.btnSpotifyNoticeAction.dataset.targetSub = "playlist";
    } else {
      el.spotifyNoticeTitle.textContent = "Spotify nog niet gekoppeld";
      el.spotifyNoticeDesc.textContent = "Radio 2 speelt direct. Voor Spotify tijdens reclame log je 1× in met Premium (losse app hoeft niet open).";
      el.btnSpotifyNoticeAction.textContent = "Koppel →";
      el.btnSpotifyNoticeAction.dataset.targetSub = "playlist";
    }
  }

  function showSpotifyModal({ title, desc, steps = [], targetSub = "playlist", ctaText = "Open instellingen →" }) {
    state.spotifyModalTargetSub = targetSub;
    el.spotifyModalTitle.textContent = title;
    el.spotifyModalDesc.textContent = desc;
    el.spotifyModalSteps.innerHTML = steps.map((s) => `<li>${s}</li>`).join("");
    el.spotifyModalSteps.classList.toggle("hidden", !steps.length);
    el.btnSpotifyModalGo.textContent = ctaText;
    el.spotifyModalBackdrop.classList.remove("hidden");
  }

  function closeSpotifyModal() {
    el.spotifyModalBackdrop.classList.add("hidden");
  }

  function showSpotifyNotReadyModal(customError = "") {
    if (state.outputMode === "sonos") {
      if (!state.config.sonos_speaker_ip) {
        showSpotifyModal({
          title: "Kies eerst een Sonos-kamer",
          desc: "Je hebt Sonos als geluidsoutput gekozen, maar er is nog geen Sonos-speaker geselecteerd. De Spotify-app hoeft niet open te staan.",
          steps: [
            "Klik hieronder op <strong>Kies Sonos-kamer</strong>.",
            "Klik op <strong>Zoek boxen</strong> en selecteer je kamer.",
            "Kies daarna bij <em>Spotify-afspeellijst</em> jouw Sonos Favoriet.",
          ],
          targetSub: "speaker",
          ctaText: "Kies Sonos-kamer →",
        });
      } else {
        showSpotifyModal({
          title: "Kies een Sonos Favoriet voor Spotify",
          desc: "Sonos speelt Spotify zelfstandig af via Sonos Favorieten (je hoeft de Spotify-app niet open te laten staan en hebt geen Client ID nodig).",
          steps: [
            "Open de Sonos-app en sla je Spotify-afspeellijst 1× op bij <strong>Sonos Favorieten</strong>.",
            "Klik hieronder op <strong>Kies Sonos Favoriet</strong> en druk op <strong>Vernieuw</strong>.",
            "Selecteer je afspeellijst — daarna werkt Spotify direct op Play!",
          ],
          targetSub: "playlist",
          ctaText: "Kies Sonos Favoriet →",
        });
      }
      return;
    }

    if (state.outputMode === "chromecast") {
      if (!state.config.chromecast_ip) {
        showSpotifyModal({
          title: "Kies eerst een Chromecast",
          desc: "Selecteer je Chromecast of Google Nest speaker op Wi-Fi voordat je start.",
          steps: [
            "Klik hieronder op <strong>Kies Chromecast</strong>.",
            "Klik op <strong>Zoek Cast</strong> (of vul het IP-adres in) en kies je apparaat.",
          ],
          targetSub: "speaker",
          ctaText: "Kies Chromecast →",
        });
        return;
      }
      if (!hasSpotifyTokens()) {
        showSpotifyModal({
          title: "Koppel eerst Spotify Premium voor Chromecast",
          desc: "Radio 2 speelt direct via Google Cast, maar voor muziek tijdens reclame op Chromecast is een eenmalige Spotify Connect-login nodig.",
          steps: [
            "Open <strong>Instellingen → Spotify-afspeellijst</strong> via de knop hieronder.",
            "Vul 1× je gratis <strong>Spotify Client ID</strong> in en klik op <strong>Koppel met Spotify Premium</strong>.",
          ],
          targetSub: "playlist",
          ctaText: "Koppel Spotify →",
        });
        return;
      }
      if (customError) {
        showSpotifyModal({
          title: "Chromecast / Spotify melding",
          desc: customError,
          steps: [
            "Open 1× de Spotify-app en cast kort naar deze speaker als hij niet in Spotify Connect verschijnt.",
            "Werkt een Google Nest speaker niet met Spotify Connect? Gebruik dan <strong>Deze pc (Browser)</strong> + Chrome <strong>Tabblad casten</strong> — dat werkt altijd 100%!",
          ],
          targetSub: "speaker",
          ctaText: "Naar Chromecast-instellingen →",
        });
        return;
      }
    }

    if (window.location.hostname === "localhost") {
      showSpotifyModal({
        title: "Open eerst via 127.0.0.1:8000",
        desc: "Spotify blokkeert inloggen en afspelen op het adres 'localhost'. Via 127.0.0.1 werkt het direct.",
        steps: [
          "Klik hieronder om de pagina op <strong>http://127.0.0.1:8000</strong> te openen.",
          "Koppel daar eenmalig je Spotify Premium account.",
        ],
        targetSub: "loopback",
        ctaText: "Open 127.0.0.1:8000 →",
      });
      return;
    }

    if (customError || state.spotifyErrorMessage) {
      const msg = customError || state.spotifyErrorMessage;
      showSpotifyModal({
        title: "Spotify kon nog niet starten",
        desc: msg,
        steps: [
          "Controleer dat je bent ingelogd met een <strong>Spotify Premium</strong>-account.",
          "Zorg dat in Chrome/Edge <strong>Beveiligde inhoud (DRM)</strong> aan staat voor deze pagina.",
          "De losse Spotify-app op je pc hoeft <strong>niet</strong> open te staan; muziek speelt direct in dit tabblad.",
        ],
        targetSub: "playlist",
        ctaText: "Naar Spotify-instellingen →",
      });
      return;
    }

    showSpotifyModal({
      title: "Koppel eerst Spotify (1 minuut)",
      desc: "Radio 2 speelt direct, maar om muziek van Spotify af te spelen in deze browser moet je eenmalig inloggen. De losse Spotify-app op je pc hoeft hiervoor NIET open te staan.",
      steps: [
        "Open <strong>Instellingen → Spotify-afspeellijst</strong> via de knop hieronder.",
        "Vul 1× je gratis <strong>Spotify Client ID</strong> in (het korte stappenplan staat er direct onder).",
        "Klik op <strong>Koppel met Spotify Premium</strong> — daarna werkt Play direct in dit tabblad!",
      ],
      targetSub: "playlist",
      ctaText: "Koppel Spotify nu →",
    });
  }

  // ---------- Spotify Web Playback SDK ----------
  window.onSpotifyWebPlaybackSDKReady = () => {
    state.sdkReady = true;
    if (bootConfigLoaded) {
      initSpotifyPlayerIfLoggedIn();
    }
  };

  function initSpotifyPlayerIfLoggedIn() {
    if (spotifyInitPromise) return spotifyInitPromise;
    spotifyInitPromise = _runInitSpotifyPlayerIfLoggedIn().finally(() => {
      spotifyInitPromise = null;
    });
    return spotifyInitPromise;
  }

  async function _runInitSpotifyPlayerIfLoggedIn() {
    const token = await getValidAccessToken();
    if (!token) {
      updateSpotifyUiDisconnected();
      return;
    }

    el.spotifySetupBox.classList.add("hidden");
    el.spotifyConnectedBox.classList.remove("hidden");
    state.spotifyErrorMessage = "";

    try {
      const me = await spotifyApi("/me");
      const name = me.display_name || me.email || "Spotify-gebruiker";
      state.spotifyUserName = name;
      el.spotifyUserLabel.textContent = me.product === "premium" ? `Ingelogd als ${name} (Premium)` : `Ingelogd als ${name}`;
      if (me.product && me.product !== "premium") {
        state.spotifyStatus = "error";
        state.spotifyErrorMessage = "Spotify staat browser-afspelen alleen toe met Spotify Premium. Voor Sonos heb je deze browser-koppeling niet nodig.";
        setSpotifyPill("Spotify: Premium nodig", "warn");
        renderSpotifyReadinessUi();
      }
    } catch (_) {}

    await loadSpotifyPlaylists();
    if (!state.sdkReady || !window.Spotify) {
      state.spotifyStatus = "connecting";
      setSpotifyPill("Spotify: SDK laden...", "warn");
      renderSpotifyReadinessUi();
      return;
    }
    if (state.spotifyPlayer) {
      renderSpotifyReadinessUi();
      return;
    }

    state.spotifyStatus = "connecting";
    setSpotifyPill("Spotify: speler verbinden...", "warn");
    renderSpotifyReadinessUi();

    const player = new window.Spotify.Player({
      name: "Top 2000 Non-Stop",
      getOAuthToken: async (cb) => {
        const fresh = await getValidAccessToken();
        if (fresh) cb(fresh);
      },
      volume: 0.01,
    });

    player.addListener("ready", ({ device_id }) => {
      state.spotifyDeviceId = device_id;
      state.spotifyStatus = "ready";
      state.spotifyErrorMessage = "";
      setSpotifyPill("Spotify: klaar (Premium)", "live");
      if (state.spotifyUserName) el.spotifyUserLabel.textContent = `Ingelogd als ${state.spotifyUserName} (Premium)`;
      renderSpotifyReadinessUi();
      renderPlayerHero();
    });
    player.addListener("not_ready", () => {
      state.spotifyDeviceId = null;
      state.spotifyStatus = "error";
      state.spotifyErrorMessage = "Spotify browser-speler is offline gegaan. Ververs de pagina om opnieuw te verbinden.";
      setSpotifyPill("Spotify: offline", "warn");
      renderSpotifyReadinessUi();
      renderPlayerHero();
    });
    player.addListener("initialization_error", ({ message }) => {
      state.spotifyDeviceId = null;
      state.spotifyStatus = "error";
      state.spotifyErrorMessage = `Browser blokkeert de Spotify-speler (${message || "DRM/EME fout"}). Zet 'Beveiligde inhoud (DRM)' aan in Chrome/Edge en gebruik http://127.0.0.1:8000.`;
      setSpotifyPill("Spotify: browser blokkeert DRM", "warn");
      renderSpotifyReadinessUi();
      renderPlayerHero();
    });
    player.addListener("authentication_error", () => {
      state.spotifyDeviceId = null;
      state.spotifyStatus = "error";
      state.spotifyErrorMessage = "Je Spotify-sessie is verlopen. Klik op Uitloggen en koppel opnieuw met Spotify Premium.";
      setSpotifyPill("Spotify: opnieuw inloggen", "warn");
      renderSpotifyReadinessUi();
      renderPlayerHero();
    });
    player.addListener("account_error", () => {
      state.spotifyDeviceId = null;
      state.spotifyStatus = "error";
      state.spotifyErrorMessage = "Spotify Premium is vereist om rechtstreeks in de browser af te spelen.";
      setSpotifyPill("Spotify: Premium nodig", "warn");
      renderSpotifyReadinessUi();
      renderPlayerHero();
    });

    player.addListener("player_state_changed", async (ps) => {
      if (!ps || !ps.track_window || !ps.track_window.current_track) return;
      const track = ps.track_window.current_track;
      const title = track.name || "";
      const artist = (track.artists || []).map((a) => a.name).join(", ");
      const img = upgradeSpotifyArt(track.album?.images?.[0]?.url || "");
      if (track.uri) state.lastSpotifyTrackUri = track.uri;
      if (typeof ps.position === "number") state.lastSpotifyPositionMs = ps.position;

      const changed = title !== state.browserSpotifyNowPlaying.title || artist !== state.browserSpotifyNowPlaying.artist;
      state.browserSpotifyNowPlaying = { ...state.browserSpotifyNowPlaying, title, artist, artwork_url: img };
      renderPlayerHero();

      if (changed && title) {
        try {
          const r = await fetch(`/api/top2000/lookup?artist=${encodeURIComponent(artist)}&title=${encodeURIComponent(title)}`);
          if (r.ok) {
            const d = await r.json();
            if (state.browserSpotifyNowPlaying.title === title && state.browserSpotifyNowPlaying.artist === artist) {
              state.browserSpotifyNowPlaying.top2000_peak = d.peak || null;
              renderPlayerHero();
            }
          }
        } catch (_) {}
      }
    });

    // Assign synchronously before awaiting connect() so no duplicate player can ever be created
    state.spotifyPlayer = player;
    const connected = await player.connect();
    if (!connected && state.spotifyPlayer === player) {
      state.spotifyPlayer = null;
    }
  }

  function updateSpotifyUiDisconnected() {
    state.spotifyStatus = "disconnected";
    state.spotifyDeviceId = null;
    state.spotifyErrorMessage = "";
    el.spotifySetupBox.classList.remove("hidden");
    el.spotifyConnectedBox.classList.add("hidden");
    setSpotifyPill("Spotify: niet gekoppeld", "muted");
    renderSpotifyReadinessUi();
  }

  function setSpotifyPill(text, style) {
    el.spotifyPill.textContent = text;
    el.spotifyPill.className = `pill pill-${style}`;
  }

  async function waitForSpotifyDevice(timeoutMs = 4500) {
    if (state.spotifyDeviceId) return true;
    if (state.spotifyStatus !== "connecting") return false;
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (state.spotifyDeviceId) return true;
      if (state.spotifyStatus !== "connecting") return false;
      await new Promise((r) => setTimeout(r, 200));
    }
    return Boolean(state.spotifyDeviceId);
  }

  async function playSpotifyContext(playlistUri, extraBody = {}) {
    const devId = encodeURIComponent(state.spotifyDeviceId);
    const sendPlay = (payload) =>
      spotifyApi(`/me/player/play?device_id=${devId}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });

    try {
      await sendPlay({ context_uri: playlistUri, ...extraBody });
    } catch (err) {
      if (err.status === 404) {
        await spotifyApi("/me/player", {
          method: "PUT",
          body: JSON.stringify({ device_ids: [state.spotifyDeviceId], play: false }),
        }).catch(() => {});
        await new Promise((r) => setTimeout(r, 450));
        await sendPlay({ context_uri: playlistUri, ...extraBody });
      } else if (err.status === 400 && extraBody.offset) {
        await sendPlay({ context_uri: playlistUri });
      } else {
        throw err;
      }
    }

    // Shuffle is best-effort and must never break playback
    try {
      await new Promise((r) => setTimeout(r, 300));
      await spotifyApi(`/me/player/shuffle?state=true&device_id=${devId}`, { method: "PUT" });
    } catch (_) {}
  }

  function formatSpotifyPlayError(err) {
    const raw = String(err?.message || err || "");
    if (err?.status === 403 || raw.includes("PREMIUM_REQUIRED")) {
      return "Spotify weigert afspelen (403). Controleer of je account Spotify Premium heeft en of je eigen Client ID goed staat in de Spotify Developer Dashboard.";
    }
    if (err?.status === 401) {
      return "Je Spotify-sessie is verlopen (401). Log opnieuw in via Instellingen → Spotify-afspeellijst.";
    }
    if (err?.status === 404) {
      return "De Spotify browser-speler werd niet gevonden (404). Ververs de pagina en klik opnieuw op Play.";
    }
    return `Spotify kon niet starten: ${raw}`;
  }

  async function loadSpotifyPlaylists() {
    try {
      const data = await spotifyApi("/me/playlists?limit=50");
      state.spotifyPlaylists = data.items || [];
      el.playlistSelect.innerHTML = "";

      const defaultOpt = document.createElement("option");
      defaultOpt.value = DEFAULT_PLAYLIST_URI;
      defaultOpt.textContent = `⭐ ${DEFAULT_PLAYLIST_NAME} (standaard)`;
      el.playlistSelect.appendChild(defaultOpt);

      for (const pl of state.spotifyPlaylists) {
        if (pl.uri === DEFAULT_PLAYLIST_URI) continue;
        const opt = document.createElement("option");
        opt.value = pl.uri;
        opt.textContent = `${pl.name} (${pl.tracks?.total ?? "?"} nummers)`;
        el.playlistSelect.appendChild(opt);
      }

      const preferredUri = localStorage.getItem("user_playlist_uri") || state.config.spotify_playlist_uri || DEFAULT_PLAYLIST_URI;
      if (preferredUri) {
        const exists = Array.from(el.playlistSelect.options).some((o) => o.value === preferredUri);
        if (!exists) {
          const custom = document.createElement("option");
          custom.value = preferredUri;
          custom.textContent = localStorage.getItem("user_playlist_name") || state.config.spotify_playlist_name || preferredUri;
          el.playlistSelect.appendChild(custom);
        }
        el.playlistSelect.value = preferredUri;
      }
      updateSettingsSummaries();
    } catch (_) {}
  }

  async function startOrResumeSpotifyPlayback(newTrack = true) {
    if (!state.spotifyDeviceId) {
      const ready = await waitForSpotifyDevice(4500);
      if (!ready || !state.spotifyPlayer || !state.spotifyDeviceId) {
        return {
          ok: false,
          error: state.spotifyErrorMessage || "Spotify is nog niet gekoppeld aan deze browser.",
        };
      }
    }
    const playlistUri = el.playlistSelect.value || state.config.spotify_playlist_uri || DEFAULT_PLAYLIST_URI;
    try { await state.spotifyPlayer.setVolume(0.001); } catch (_) {}

    try {
      if (playlistUri && state.spotifyStartedPlaylistUri !== playlistUri) {
        const plObj = state.spotifyPlaylists.find((p) => p.uri === playlistUri);
        let total = plObj?.tracks?.total || 0;
        if (total <= 1 && playlistUri.startsWith("spotify:playlist:")) {
          try {
            const plId = playlistUri.split(":").pop();
            const plMeta = await spotifyApi(`/playlists/${plId}/tracks?limit=1&fields=total`);
            total = plMeta?.total || 0;
          } catch (_) {}
        }
        const extra = total > 1 ? { offset: { position: Math.floor(Math.random() * Math.min(total, 200)) } } : {};
        await playSpotifyContext(playlistUri, extra);
        state.spotifyStartedPlaylistUri = playlistUri;
        state.spotifyErrorMessage = "";
        renderSpotifyReadinessUi();
        return { ok: true };
      }

      if (newTrack) {
        try {
          await state.spotifyPlayer.resume();
          await state.spotifyPlayer.nextTrack();
          return { ok: true };
        } catch (_) {}
      } else {
        try {
          await state.spotifyPlayer.resume();
          await new Promise((r) => setTimeout(r, 350));
          const cur = await state.spotifyPlayer.getCurrentState();
          if (cur && !cur.paused) return { ok: true };
        } catch (_) {}

        if (playlistUri && state.lastSpotifyTrackUri) {
          await playSpotifyContext(playlistUri, {
            offset: { uri: state.lastSpotifyTrackUri },
            position_ms: state.lastSpotifyPositionMs || 0,
          });
          return { ok: true };
        }
      }

      if (playlistUri) {
        await playSpotifyContext(playlistUri);
        state.spotifyStartedPlaylistUri = playlistUri;
      }
      state.spotifyErrorMessage = "";
      renderSpotifyReadinessUi();
      return { ok: true };
    } catch (err) {
      const msg = formatSpotifyPlayError(err);
      state.spotifyErrorMessage = msg;
      renderSpotifyReadinessUi();
      return { ok: false, error: msg };
    }
  }

  async function pauseSpotifyPlayback() {
    if (!state.spotifyPlayer) return;
    try {
      const cur = await state.spotifyPlayer.getCurrentState();
      if (cur && cur.track_window?.current_track?.uri) {
        state.lastSpotifyTrackUri = cur.track_window.current_track.uri;
        state.lastSpotifyPositionMs = cur.position || 0;
      }
      await state.spotifyPlayer.pause();
    } catch (_) {}
  }

  // ---------- Audio & Crossfade Engine ----------
  function cancelPendingFade() {
    if (state.fadeDelayTimer !== null) { clearTimeout(state.fadeDelayTimer); state.fadeDelayTimer = null; }
    if (state.fadeRafId !== null) { cancelAnimationFrame(state.fadeRafId); state.fadeRafId = null; }
  }

  function applyVolumes(radioVol, spotifyVol) {
    state.currentRadioVol = Math.max(0, Math.min(1, radioVol));
    state.currentSpotifyVol = Math.max(0, Math.min(1, spotifyVol));
    el.radioAudio.volume = state.currentRadioVol;
    if (state.spotifyPlayer) state.spotifyPlayer.setVolume(state.currentSpotifyVol).catch(() => {});
  }

  function animateCrossfade(toSpotify, durationMs, onDone) {
    cancelPendingFade();
    const startRadio = state.currentRadioVol, startSpotify = state.currentSpotifyVol;
    const endRadio = toSpotify ? 0 : state.radioVolumeTarget;
    const endSpotify = toSpotify ? state.spotifyVolumeTarget : 0;
    const dur = Math.max(150, durationMs || 2000);
    const t0 = performance.now();

    function step(now) {
      const p = Math.min(1, (now - t0) / dur);
      const ease = 0.5 - 0.5 * Math.cos(Math.PI * p);
      applyVolumes(startRadio + (endRadio - startRadio) * ease, startSpotify + (endSpotify - startSpotify) * ease);
      if (p < 1) state.fadeRafId = requestAnimationFrame(step);
      else { state.fadeRafId = null; if (onDone) onDone(); }
    }
    state.fadeRafId = requestAnimationFrame(step);
  }

  let commercialSuggestTimer = null;

  function shouldSuggestCommercialNow() {
    const now = new Date();
    const h = now.getHours();
    const m = now.getMinutes();
    if (h >= 0 && h <= 5) return false;
    const skipNews = Boolean(state.config.skip_news_and_traffic);
    return skipNews ? (m >= 57 || m <= 7) : (m >= 57 || m === 0 || (m >= 3 && m <= 7));
  }

  function hideCommercialSuggestion() {
    if (commercialSuggestTimer) { clearTimeout(commercialSuggestTimer); commercialSuggestTimer = null; }
    if (el.commercialSuggestCard) el.commercialSuggestCard.classList.add("hidden");
  }

  function maybeShowCommercialSuggestion() {
    if (!el.commercialSuggestCard) return;
    if (!isRadioMode() || !shouldSuggestCommercialNow()) {
      hideCommercialSuggestion();
      return;
    }
    el.commercialSuggestCard.classList.remove("hidden");
    if (commercialSuggestTimer) clearTimeout(commercialSuggestTimer);
    commercialSuggestTimer = setTimeout(hideCommercialSuggestion, 45_000);
  }

  if (el.btnDismissCommercialSuggest) {
    el.btnDismissCommercialSuggest.addEventListener("click", hideCommercialSuggestion);
  }
  if (el.btnAcceptCommercialSuggest) {
    el.btnAcceptCommercialSuggest.addEventListener("click", async () => {
      hideCommercialSuggestion();
      if (state.outputMode === "browser" && !state.spotifyDeviceId && state.spotifyStatus !== "connecting") {
        showSpotifyNotReadyModal();
        return;
      }
      await apiPost("/api/mode", { mode: "commercial", mid_break: true }).catch(() => {});
    });
  }

  function executeAudioSwitch(targetMode, fadeDelayMs, crossfadeMs, newTrack) {
    if (targetMode !== "radio") hideCommercialSuggestion();
    if (state.outputMode === "sonos") return;
    if (state.outputMode === "chromecast") {
      if (!state.chromecastActive) return;
      const toSpotify = targetMode === "commercial" || targetMode === "manual_spotify";
      const runCast = async () => {
        if (toSpotify) {
          await new Promise((r) => setTimeout(r, Math.max(800, crossfadeMs)));
          const res = await startOrResumeChromecastSpotify(newTrack);
          if (!res.ok && targetMode === "manual_spotify") {
            showSpotifyNotReadyModal(res.error || "");
          }
        } else {
          await pauseChromecastSpotify();
        }
      };
      if (fadeDelayMs > 0) setTimeout(runCast, fadeDelayMs);
      else runCast();
      return;
    }
    if (!state.listening) return;
    cancelPendingFade();
    const toSpotify = targetMode === "commercial" || targetMode === "manual_spotify";
    const run = async () => {
      state.fadeDelayTimer = null;
      if (toSpotify) {
        const res = await startOrResumeSpotifyPlayback(newTrack);
        if (res && res.ok) {
          animateCrossfade(true, crossfadeMs);
        } else if (targetMode === "manual_spotify") {
          showSpotifyNotReadyModal(res?.error || "");
          await apiPost("/api/mode", { mode: "radio" }).catch(() => {});
        } else {
          // Automatic commercial switch while Spotify isn't connected yet
          animateCrossfade(true, crossfadeMs);
          renderSpotifyReadinessUi();
        }
      } else {
        ensureRadioPlaying();
        animateCrossfade(false, crossfadeMs, () => pauseSpotifyPlayback());
      }
    };
    if (fadeDelayMs > 0) state.fadeDelayTimer = setTimeout(run, fadeDelayMs);
    else run();
  }

  function ensureRadioPlaying() {
    if (!state.listening) return;
    if (!el.radioAudio.src || el.radioAudio.paused) {
      el.radioAudio.src = `/api/radio-stream?t=${Date.now()}`;
      el.radioAudio.play().catch(() => {});
    }
  }

  async function stopBrowserAudio() {
    hideCommercialSuggestion();
    state.listening = false;
    cancelPendingFade();
    el.radioAudio.pause();
    el.radioAudio.removeAttribute("src");
    el.radioAudio.load();
    await pauseSpotifyPlayback();
    applyVolumes(0, 0);
  }

  async function startBrowserAudio() {
    const isSpotifyMode = !isRadioMode();
    if (isSpotifyMode && !state.spotifyDeviceId && state.spotifyStatus !== "connecting") {
      showSpotifyNotReadyModal();
      return;
    }

    if (state.spotifyPlayer && typeof state.spotifyPlayer.activateElement === "function") {
      try { await state.spotifyPlayer.activateElement(); } catch (_) {}
    }

    state.listening = true;
    el.radioAudio.src = `/api/radio-stream?t=${Date.now()}`;
    applyVolumes(isSpotifyMode ? 0 : state.radioVolumeTarget, 0);
    try { await el.radioAudio.play(); } catch (_) {}
    if (isSpotifyMode) {
      const res = await startOrResumeSpotifyPlayback(false);
      if (res && res.ok) {
        animateCrossfade(true, 1000);
      } else {
        await stopBrowserAudio();
        showSpotifyNotReadyModal(res?.error || "");
      }
    } else {
      maybeShowCommercialSuggestion();
    }
  }

  async function toggleListening() {
    if (state.outputMode === "sonos") {
      if (!state.sonosActive && (!state.config.sonos_speaker_ip || (!isRadioMode() && !state.config.sonos_favorite_title))) {
        showSpotifyNotReadyModal();
        return;
      }
      el.btnStartStop.disabled = true;
      try {
        if (!state.sonosActive) { await apiPost("/api/sonos/start"); state.sonosActive = true; maybeShowCommercialSuggestion(); }
        else { await apiPost("/api/sonos/stop"); state.sonosActive = false; hideCommercialSuggestion(); }
      } catch (err) {
        showSpotifyNotReadyModal(`Kon Sonos niet bedienen: ${err.message}`);
      } finally {
        el.btnStartStop.disabled = false;
        renderPlayerHero();
      }
      return;
    }
    if (state.outputMode === "chromecast") {
      if (!state.chromecastActive && !state.config.chromecast_ip) {
        showSpotifyNotReadyModal();
        return;
      }
      el.btnStartStop.disabled = true;
      try {
        if (!state.chromecastActive) {
          await apiPost("/api/chromecast/start");
          state.chromecastActive = true;
          if (!isRadioMode()) {
            const res = await startOrResumeChromecastSpotify(false);
            if (!res.ok) showSpotifyNotReadyModal(res.error || "");
          }
        } else {
          await pauseChromecastSpotify();
          await apiPost("/api/chromecast/stop");
          state.chromecastActive = false;
        }
      } catch (err) {
        showSpotifyNotReadyModal(`Kon Chromecast niet bedienen: ${err.message}`);
      } finally {
        el.btnStartStop.disabled = false;
        renderPlayerHero();
      }
      return;
    }
    if (!state.listening) await startBrowserAudio();
    else await stopBrowserAudio();
    renderPlayerHero();
  }

  el.radioAudio.addEventListener("error", () => {
    if (state.listening) {
      setTimeout(() => {
        if (state.listening) {
          el.radioAudio.src = `/api/radio-stream?t=${Date.now()}`;
          el.radioAudio.play().catch(() => {});
        }
      }, 2000);
    }
  });

  // ---------- Main Player Rendering ----------
  function syncMainVolumeSlider() {
    if (state.outputMode === "sonos") {
      el.volMain.value = state.sonosVolume;
      el.volMainVal.textContent = `${state.sonosVolume}%`;
    } else if (state.outputMode === "chromecast") {
      el.volMain.value = state.chromecastVolume;
      el.volMainVal.textContent = `${state.chromecastVolume}%`;
    } else if (isRadioMode()) {
      const pct = Math.round(state.radioVolumeTarget * 100);
      el.volMain.value = pct;
      el.volMainVal.textContent = `${pct}%`;
    } else {
      const pct = Math.round(state.spotifyVolumeTarget * 100);
      el.volMain.value = pct;
      el.volMainVal.textContent = `${pct}%`;
    }
  }

  function renderPlayerHero() {
    const radio = isRadioMode();
    const playing = isActivePlayback();

    el.btnSegRadio.classList.toggle("active", radio);
    el.btnSegSpotify.classList.toggle("active", !radio);
    el.eqRadio.classList.toggle("is-invisible", !radio);
    el.eqSpotify.classList.toggle("is-invisible", radio);
    el.eqRadio.classList.toggle("playing", radio && playing);
    el.eqSpotify.classList.toggle("playing", !radio && playing);

    let subtitle = "";
    if (!playing) {
      subtitle = "Gepauzeerd — druk op Play om te starten";
    } else if (radio) {
      if (state.streamStatus === "connecting") subtitle = `Verbinden met ${state.stationName}...`;
      else if (state.streamStatus === "reconnecting") subtitle = `Herverbinden met ${state.stationName}...`;
      else if (state.streamStatus === "error") subtitle = "Verbinding onderbroken — herverbindt...";
      else subtitle = "Schakelt bij reclame automatisch naar Spotify";
    } else {
      subtitle = `Schakelt terug naar ${state.stationName} na de reclame`;
    }
    el.modeSubtitle.textContent = subtitle;
    el.modeSubtitle.classList.toggle("is-spotify", playing && !radio);

    let np;
    if (radio) {
      np = state.radioNowPlaying;
    } else if (state.outputMode === "sonos") {
      np = state.sonosNowPlaying.title
        ? state.sonosNowPlaying
        : { title: state.config.sonos_favorite_title || "Spotify op Sonos", artist: state.config.sonos_speaker_name || "Nummer ophalen van Sonos...", artwork_url: "", top2000_peak: null };
    } else if (state.outputMode === "chromecast") {
      np = state.browserSpotifyNowPlaying.title
        ? state.browserSpotifyNowPlaying
        : {
            title: state.config.spotify_playlist_name || DEFAULT_PLAYLIST_NAME,
            artist: state.config.chromecast_name ? `Spotify op ${state.config.chromecast_name}` : "Chromecast",
            artwork_url: "",
            top2000_peak: null,
          };
    } else {
      np = state.browserSpotifyNowPlaying.title
        ? state.browserSpotifyNowPlaying
        : { title: state.config.spotify_playlist_name || DEFAULT_PLAYLIST_NAME, artist: state.spotifyDeviceId ? "Klaar op Spotify" : "Koppel Spotify in Instellingen", artwork_url: "", top2000_peak: null };
    }

    el.heroTitle.textContent = np.title || (radio ? `${state.stationName} Live` : "Spotify");
    el.heroArtist.textContent = np.artist || (radio ? "Top 2000 Non-Stop" : "");

    const targetCover = np.artwork_url || (radio ? "/static/logo.png?v=8" : "/static/default_playlist_cover.jpg?v=8");
    if (targetCover !== state.lastDisplayedCoverUrl) {
      state.lastDisplayedCoverUrl = targetCover;
      el.heroCover.src = targetCover;
    }
    updateAmbientGlowFromCover();

    const peak = np.top2000_peak;
    if (peak && peak.best_position) {
      el.t2kBest.textContent = `#${peak.best_position}`;
      el.t2kPeakYear.textContent = String(peak.best_year);
      if (peak.last_year < 2026) {
        el.t2kCol3Lbl.textContent = "LAATST IN";
        el.t2kCol3Val.textContent = String(peak.last_year);
      } else {
        el.t2kCol3Lbl.textContent = "NOTERINGEN";
        el.t2kCol3Val.textContent = `${peak.appearances}×`;
      }
      el.top2000Strip.classList.remove("is-invisible");
    } else {
      el.top2000Strip.classList.add("is-invisible");
    }

    // Transport buttons: Prev/Next on Spotify, TOP 2000 circle button on Radio 2 (same locked slot!)
    el.iconPlay.classList.toggle("hidden", playing);
    el.iconPause.classList.toggle("hidden", !playing);
    el.btnPrevTrack.classList.toggle("is-invisible", radio);
    el.btnPrevTrack.disabled = radio;
    el.btnNextTrack.classList.toggle("is-invisible", radio);
    el.btnNextTrack.disabled = radio;
    el.btnOpenTop2000.classList.toggle("is-invisible", !radio);
    el.btnOpenTop2000.disabled = !radio;

    syncMainVolumeSlider();

    el.connectLiveDot.classList.toggle("hidden", !playing);
    el.connectLabel.textContent = playing ? "SPEELT AF OP" : "GELUIDSOUTPUT";
    if (state.outputMode === "sonos") {
      const room = state.config.sonos_speaker_name || "";
      el.connectDeviceName.textContent = room ? `Sonos • ${room}` : "Sonos";
    } else if (state.outputMode === "chromecast") {
      const cast = state.config.chromecast_name || "";
      el.connectDeviceName.textContent = cast ? `Cast • ${cast}` : "Chromecast";
    } else {
      el.connectDeviceName.textContent = "Deze pc (Browser)";
    }

    if (!radio && state.radioNowPlaying.title) {
      const rTxt = [state.radioNowPlaying.artist, state.radioNowPlaying.title].filter(Boolean).join(" – ");
      el.secondaryRadioLine.textContent = `Nu op ${state.stationName}: ${rTxt}`;
      el.secondaryRadioLine.classList.remove("is-invisible");
    } else {
      el.secondaryRadioLine.classList.add("is-invisible");
    }
  }

  // ---------- TOP 2000 VAN 2026 (LIJST 3) ----------
  function computeCurrentTop2000Slot() {
    const now = new Date();
    const isLive = now.getMonth() === 11 && now.getDate() >= 25 && now.getDate() <= 31;
    state.t2kIsLiveEdition = isLive;
    state.t2kDay = isLive ? now.getDate() : 31;
    state.t2kHour = now.getHours();
  }

  async function openTop2000Overlay() {
    computeCurrentTop2000Slot();
    el.top2000Overlay.classList.remove("hidden");
    const hrPad = String(state.t2kHour).padStart(2, "0");
    el.t2kHeaderSub.textContent = `${state.t2kDay} dec • ${hrPad}:00 uur`;

    if (!state.t2kLoaded) {
      el.t2kListContainer.innerHTML = `<div class="t2k-preview-note">Top 2000 van 2026 laden...</div>`;
      try {
        const resp = await fetch("/api/top2000/2026");
        if (resp.ok) {
          const data = await resp.json();
          state.t2kTracks = data.tracks || [];
          state.t2kLoaded = true;
        }
      } catch (_) {}
    }
    renderTop2000List();
  }

  function closeTop2000Overlay() {
    el.top2000Overlay.classList.add("hidden");
  }

  function deltaBadgeHtml(t) {
    if (t.type === "risen") return `<span class="t2k-delta delta-risen">▲ +${t.delta}</span>`;
    if (t.type === "fallen") return `<span class="t2k-delta delta-fallen">▼ ${t.delta}</span>`;
    if (t.type === "new") return `<span class="t2k-delta delta-new">★ NIEUW</span>`;
    return `<span class="t2k-delta delta-stale">—</span>`;
  }

  function matchesLiveRadioTrack(t) {
    const curTitle = (state.radioNowPlaying.title || "").trim().toLowerCase();
    const curArtist = (state.radioNowPlaying.artist || "").trim().toLowerCase();
    if (!curTitle) return false;
    return (
      t.title.toLowerCase() === curTitle &&
      (!curArtist || t.artist.toLowerCase().includes(curArtist) || curArtist.includes(t.artist.toLowerCase()))
    );
  }

  function trackRowHtml(t, showDate) {
    const live = matchesLiveRadioTrack(t);
    const subTime = showDate ? `${dayLabelNl(t.day)} ${t.time}` : t.time;
    const cover = t.cover_url || "/static/logo.png?v=8";
    return `
      <div class="t2k-row ${live ? "live" : ""}">
        <div class="t2k-pos">#${t.position}</div>
        <img class="t2k-thumb" src="${escapeHtml(cover)}" alt="" loading="lazy" />
        <div class="t2k-info">
          <div class="t2k-title">${escapeHtml(t.title)}</div>
          <div class="t2k-artist">${escapeHtml(t.artist)} • ${escapeHtml(subTime)}</div>
        </div>
        ${deltaBadgeHtml(t)}
      </div>`;
  }

  function renderTop2000List() {
    const nowHr = String(state.t2kIsLiveEdition ? new Date().getHours() : new Date().getHours()).padStart(2, "0");
    const tabs = [
      ["now", `● Nu (${nowHr}:00)`],
      ["pick", "Kies uur"],
      ["top10", "Top 10"],
      ["risers", "▲ Stijgers"],
      ["new", "★ Nieuw"],
      ["fallers", "▼ Dalers"],
    ];

    const searching = state.t2kSearchOpen && state.t2kSearchQuery.trim().length > 0;
    el.t2kFilterRow.classList.toggle("hidden", searching);
    el.t2kPickHourPanel.classList.toggle("hidden", searching || state.t2kTab !== "pick");

    if (!searching) {
      el.t2kFilterRow.innerHTML = tabs
        .map(([k, lbl]) => `<button class="filter-chip ${state.t2kTab === k ? "active" : ""}" data-tab="${k}" type="button">${lbl}</button>`)
        .join("");
      el.t2kFilterRow.querySelectorAll("button").forEach((b) => {
        b.addEventListener("click", () => { state.t2kTab = b.dataset.tab; renderTop2000List(); });
      });

      if (state.t2kTab === "pick") {
        el.t2kDayRow.innerHTML = [25, 26, 27, 28, 29, 30, 31]
          .map((d) => `<button class="filter-chip ${state.t2kDay === d ? "active" : ""}" data-day="${d}" type="button">${d} dec</button>`)
          .join("");
        el.t2kDayRow.querySelectorAll("button").forEach((b) => {
          b.addEventListener("click", () => { state.t2kDay = Number(b.dataset.day); renderTop2000List(); });
        });

        el.t2kHourRow.innerHTML = Array.from({ length: 24 }, (_, h) => h)
          .map((h) => `<button class="filter-chip ${state.t2kHour === h ? "gold-active" : ""}" data-hour="${h}" type="button">${String(h).padStart(2, "0")}:00</button>`)
          .join("");
        el.t2kHourRow.querySelectorAll("button").forEach((b) => {
          b.addEventListener("click", () => { state.t2kHour = Number(b.dataset.hour); renderTop2000List(); });
        });
      }
    }

    const all = state.t2kTracks;
    if (!all.length) return;

    if (searching) {
      const q = state.t2kSearchQuery.trim();
      const numQ = Number(q.replace(/^#/, ""));
      const low = q.toLowerCase();
      const res = all
        .filter((t) => (!Number.isNaN(numQ) && numQ > 0 && t.position === numQ) || t.title.toLowerCase().includes(low) || t.artist.toLowerCase().includes(low))
        .sort((a, b) => a.position - b.position)
        .slice(0, 120);
      el.t2kListContainer.innerHTML =
        `<div class="t2k-kicker">${res.length} RESULTATEN IN DE TOP 2000 VAN 2026</div>` +
        res.map((t) => trackRowHtml(t, true)).join("");
      return;
    }

    if (state.t2kTab === "now") {
      const slotDay = state.t2kIsLiveEdition ? new Date().getDate() : 31;
      const slotHr = new Date().getHours();
      const slotMin = new Date().getMinutes();
      const hourTracks = all.filter((t) => t.day === slotDay && t.hour === slotHr).sort((a, b) => a.unix - b.unix);
      const featured =
        hourTracks.find((t) => matchesLiveRadioTrack(t)) ||
        [...hourTracks].reverse().find((t) => Number((t.time || "00:00").split(":")[1] || 0) <= slotMin) ||
        hourTracks[0];
      const upcoming = featured ? hourTracks.filter((t) => t.unix > featured.unix) : [];
      const earlier = featured ? hourTracks.filter((t) => t.unix < featured.unix).reverse() : [];

      const parts = [];
      if (!state.t2kIsLiveEdition) {
        parts.push(`<div class="t2k-preview-note">Vooruitblik 31 dec (${String(slotHr).padStart(2, "0")}:00 uur) — van 25 t/m 31 dec springt dit automatisch naar het live uitzenduur.</div>`);
      }
      if (featured) {
        const badge = state.t2kIsLiveEdition || matchesLiveRadioTrack(featured)
          ? `● NU OP RADIO 2 • #${featured.position}`
          : `UITGELICHT IN DIT UUR • #${featured.position}`;
        parts.push(`
          <div class="t2k-featured">
            <div class="t2k-featured-top"><span>${badge}</span>${deltaBadgeHtml(featured)}</div>
            <div class="t2k-featured-body">
              <img class="t2k-featured-cover" src="${escapeHtml(featured.cover_url || "/static/logo.png?v=8")}" alt="" />
              <div class="t2k-info">
                <div class="t2k-title" style="font-size:16px;">${escapeHtml(featured.title)}</div>
                <div class="t2k-artist" style="font-size:12.5px;">${escapeHtml(featured.artist)} • ${dayLabelNl(featured.day)} ${featured.time}</div>
              </div>
            </div>
          </div>`);
      }
      if (upcoming.length) {
        parts.push(`<div class="t2k-kicker">KOMT ZO IN DIT UUR (${String(slotHr).padStart(2, "0")}:00 – ${String((slotHr + 1) % 24).padStart(2, "0")}:00)</div>`);
        parts.push(upcoming.map((t) => trackRowHtml(t, false)).join(""));
      }
      if (earlier.length) {
        parts.push(`<div class="t2k-kicker">EERDER IN DIT UUR</div>`);
        parts.push(earlier.map((t) => trackRowHtml(t, false)).join(""));
      }
      el.t2kListContainer.innerHTML = parts.join("");
    } else if (state.t2kTab === "pick") {
      const hourTracks = all.filter((t) => t.day === state.t2kDay && t.hour === state.t2kHour).sort((a, b) => a.unix - b.unix);
      const hr = String(state.t2kHour).padStart(2, "0");
      const nextHr = String((state.t2kHour + 1) % 24).padStart(2, "0");
      el.t2kListContainer.innerHTML =
        `<div class="t2k-kicker">${state.t2kDay} DEC • ${hr}:00 – ${nextHr}:00 (${hourTracks.length} NUMMERS)</div>` +
        hourTracks.map((t) => trackRowHtml(t, false)).join("");
    } else if (state.t2kTab === "top10") {
      const top = all.filter((t) => t.position >= 1 && t.position <= 10).sort((a, b) => a.position - b.position);
      el.t2kListContainer.innerHTML = `<div class="t2k-kicker">DE TOP 10 VAN 2026</div>` + top.map((t) => trackRowHtml(t, true)).join("");
    } else if (state.t2kTab === "risers") {
      const risers = all.filter((t) => t.type === "risen" && t.delta > 0).sort((a, b) => b.delta - a.delta).slice(0, 100);
      el.t2kListContainer.innerHTML = `<div class="t2k-kicker">GROOTSTE STIJGERS IN 2026</div>` + risers.map((t) => trackRowHtml(t, true)).join("");
    } else if (state.t2kTab === "new") {
      const entries = all.filter((t) => t.type === "new").sort((a, b) => a.position - b.position);
      el.t2kListContainer.innerHTML = `<div class="t2k-kicker">NIEUWE BINNENKOMERS (${entries.length})</div>` + entries.map((t) => trackRowHtml(t, true)).join("");
    } else {
      const fallers = all.filter((t) => t.type === "fallen" && t.delta < 0).sort((a, b) => a.delta - b.delta).slice(0, 100);
      el.t2kListContainer.innerHTML = `<div class="t2k-kicker">GROOTSTE DALERS IN 2026</div>` + fallers.map((t) => trackRowHtml(t, true)).join("");
    }
  }

  // ---------- INSTELLINGEN B NAVIGATION ----------
  const optPageMeta = {
    null: ["Instellingen", "Top 2000 Non-Stop"],
    playlist: ["Spotify-afspeellijst", "Jouw muziek tijdens reclameblokken"],
    speaker: ["Speaker & koppeling", "Geluidsoutput en Sonos-instellingen"],
    timing: ["Terugschakelen & timing", "Noodrem per blok, buffer en crossfade"],
    detector: ["Herkenning & gevoeligheid", "Live jingle-meter en drempelwaarden"],
    logbook: ["Logboek & statistieken", "Overgeslagen reclame en gebeurtenissen"],
  };

  function showOptionsSubPage(sub) {
    state.activeOptSub = sub;
    const [title, subtitle] = optPageMeta[sub || "null"];
    el.optionsPageTitle.textContent = title;
    el.optionsPageSub.textContent = subtitle;

    el.optMainPage.classList.toggle("hidden", sub !== null);
    el.optSubPlaylist.classList.toggle("hidden", sub !== "playlist");
    el.optSubSpeaker.classList.toggle("hidden", sub !== "speaker");
    el.optSubTiming.classList.toggle("hidden", sub !== "timing");
    el.optSubDetector.classList.toggle("hidden", sub !== "detector");
    el.optSubLogbook.classList.toggle("hidden", sub !== "logbook");

    if (sub === "detector") drawScoreChart();
    updateSettingsSummaries();
  }

  function updateSettingsSummaries() {
    const playlist =
      state.outputMode === "sonos"
        ? state.config.sonos_favorite_title || "Kies Sonos Favoriet"
        : localStorage.getItem("user_playlist_name") || state.config.spotify_playlist_name || DEFAULT_PLAYLIST_NAME;
    el.sumPlaylistLabel.textContent = playlist.replace(/^⭐\s*/, "");

    el.sumSpeakerLabel.textContent =
      state.outputMode === "sonos"
        ? state.config.sonos_speaker_name ? `Sonos • ${state.config.sonos_speaker_name}` : "Sonos"
        : state.outputMode === "chromecast"
          ? state.config.chromecast_name ? `Cast • ${state.config.chromecast_name}` : "Chromecast"
          : "Deze pc (Browser)";

    const mins = Number(state.config.safety_timeout_minutes ?? 8);
    const delay = Number(state.config.delay_seconds ?? 4);
    el.sumTimingLabel.textContent = `Noodrem ${mins} min/blok • ${delay}s buffer`;

    const iPct = Math.round((state.config.intro_threshold ?? 0.45) * 100);
    const oPct = Math.round((state.config.outro_threshold ?? 0.48) * 100);
    el.sumDetectorLabel.textContent = `Intro ${iPct}% • Outro ${oPct}%`;
  }

  function openOptionsOverlay(sub = null) {
    showOptionsSubPage(sub);
    el.optionsOverlay.classList.remove("hidden");
  }

  function closeOptionsOverlay() {
    el.optionsOverlay.classList.add("hidden");
    state.activeOptSub = null;
  }

  // ---------- SETUP C (4 FOCUS CARDS) ----------
  function renderSetupStep() {
    const s = state.setupStep;
    const isPublicWeb = Boolean(state.config.public_web_mode) || IS_ONLINE_HOST;
    el.setupCardSonos.classList.toggle("hidden", isPublicWeb);
    el.setupCardChromecast.classList.toggle("hidden", isPublicWeb);

    Array.from(el.setupDots.children).forEach((dot, i) => {
      dot.className = i === s ? "s-dot active" : i < s ? "s-dot done" : "s-dot";
    });

    [el.setupStep0, el.setupStep1, el.setupStep2, el.setupStep3].forEach((node, i) => {
      node.classList.toggle("hidden", i !== s);
    });

    el.setupCardSonos.classList.toggle("active", state.outputMode === "sonos");
    el.setupCardChromecast.classList.toggle("active", state.outputMode === "chromecast");
    el.setupCardBrowser.classList.toggle("active", state.outputMode === "browser");

    if (s === 2) {
      if (state.outputMode === "sonos") {
        el.setupMusicHint.innerHTML =
          "<strong>Spotify-app hoeft niet open te staan.</strong> Zet deze lijst in de Sonos-app 1× bij <em>Sonos Favorieten</em> (geen Client ID nodig) en kies hier je Sonos-kamer.";
        el.btnSetupOpenMusicConfig.textContent = "Sonos-kamer & favoriet kiezen →";
      } else if (state.outputMode === "chromecast") {
        el.setupMusicHint.innerHTML =
          "<strong>Radio 2 via Google Cast, reclame via Spotify Connect.</strong> Kies je Chromecast bij <em>Speaker &amp; koppeling</em> en log 1× in met Spotify Premium.";
        el.btnSetupOpenMusicConfig.textContent = "Chromecast & Spotify instellen →";
      } else {
        el.setupMusicHint.innerHTML =
          "<strong>Spotify-app hoeft niet open te staan.</strong> De muziek speelt direct in deze browser — log daarvoor 1× in met <em>Spotify Premium</em> (eigen gratis Client ID).";
        el.btnSetupOpenMusicConfig.textContent = "Koppel Spotify Premium →";
      }
    }

    el.btnSetupPrev.classList.toggle("hidden", s === 0);
    el.btnSetupNext.textContent = s === 3 ? "Start Top 2000 Non-Stop ▶" : "Doorgaan";
    el.btnSetupNext.classList.toggle("finish", s === 3);
  }

  function openSetupOverlay() {
    state.setupStep = 0;
    renderSetupStep();
    el.setupOverlay.classList.remove("hidden");
  }

  function finishSetupOverlay() {
    localStorage.setItem("top2000_web_setup_done", "1");
    el.setupOverlay.classList.add("hidden");
  }

  // ---------- Quick Speaker Picker Sheet ----------
  const speakerIconSvg = `
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <rect x="4" y="2" width="16" height="20" rx="3"/>
      <circle cx="12" cy="14" r="4"/>
      <circle cx="12" cy="6.5" r="1" fill="currentColor"/>
    </svg>`;

  function renderQuickSpeakerSheet() {
    const isPublicWeb = Boolean(state.config.public_web_mode) || IS_ONLINE_HOST;
    const rows = [];

    if (!isPublicWeb) {
      if (state.sonosSpeakers.length > 0) {
        for (const spk of state.sonosSpeakers) {
          const active = state.outputMode === "sonos" && state.config.sonos_speaker_ip === spk.ip;
          rows.push(`
            <button class="speaker-item ${active ? "active" : ""}" data-kind="sonos" data-ip="${escapeHtml(spk.ip)}" type="button">
              <span class="speaker-item-icon">${speakerIconSvg}</span>
              <span class="speaker-item-info">
                <div class="speaker-item-title">Sonos • ${escapeHtml(spk.group_label)}</div>
                <div class="speaker-item-sub">${active ? "Verbonden via Wi-Fi" : `Sonos speaker (${escapeHtml(spk.ip)})`}</div>
              </span>
              ${active ? `<span class="speaker-active-tag">Actief</span>` : ""}
            </button>`);
        }
      } else if (state.config.sonos_speaker_ip) {
        const active = state.outputMode === "sonos";
        rows.push(`
          <button class="speaker-item ${active ? "active" : ""}" data-kind="sonos" data-ip="${escapeHtml(state.config.sonos_speaker_ip)}" type="button">
            <span class="speaker-item-icon">${speakerIconSvg}</span>
            <span class="speaker-item-info">
              <div class="speaker-item-title">Sonos • ${escapeHtml(state.config.sonos_speaker_name || state.config.sonos_speaker_ip)}</div>
              <div class="speaker-item-sub">${state.isScanningSonos ? "Andere Sonos-kamers zoeken..." : "Opgeslagen Sonos speaker"}</div>
            </span>
            ${active ? `<span class="speaker-active-tag">Actief</span>` : ""}
          </button>`);
      } else if (state.isScanningSonos) {
        rows.push(`<div class="match-meta" style="text-align:center;padding:8px 0;">Sonos speakers zoeken op Wi-Fi...</div>`);
      }

      if (state.chromecastDevices.length > 0) {
        for (const dev of state.chromecastDevices) {
          const active = state.outputMode === "chromecast" && state.config.chromecast_ip === dev.ip && Number(state.config.chromecast_port || 8009) === Number(dev.port || 8009);
          rows.push(`
            <button class="speaker-item ${active ? "active" : ""}" data-kind="chromecast" data-ip="${escapeHtml(dev.ip)}" data-port="${escapeHtml(dev.port || 8009)}" type="button">
              <span class="speaker-item-icon">${speakerIconSvg}</span>
              <span class="speaker-item-info">
                <div class="speaker-item-title">Cast • ${escapeHtml(dev.name)}</div>
                <div class="speaker-item-sub">${escapeHtml(dev.model || "Chromecast")} (${escapeHtml(dev.ip)})</div>
              </span>
              ${active ? `<span class="speaker-active-tag">Actief</span>` : ""}
            </button>`);
        }
      } else if (state.config.chromecast_ip) {
        const active = state.outputMode === "chromecast";
        rows.push(`
          <button class="speaker-item ${active ? "active" : ""}" data-kind="chromecast" data-ip="${escapeHtml(state.config.chromecast_ip)}" data-port="${escapeHtml(state.config.chromecast_port || 8009)}" type="button">
            <span class="speaker-item-icon">${speakerIconSvg}</span>
            <span class="speaker-item-info">
              <div class="speaker-item-title">Cast • ${escapeHtml(state.config.chromecast_name || state.config.chromecast_ip)}</div>
              <div class="speaker-item-sub">${state.isScanningChromecast ? "Chromecasts zoeken..." : "Opgeslagen Chromecast"}</div>
            </span>
            ${active ? `<span class="speaker-active-tag">Actief</span>` : ""}
          </button>`);
      } else if (state.isScanningChromecast) {
        rows.push(`<div class="match-meta" style="text-align:center;padding:8px 0;">Chromecasts zoeken op Wi-Fi...</div>`);
      }
    }

    const browserActive = state.outputMode === "browser";
    rows.push(`
      <button class="speaker-item ${browserActive ? "active" : ""}" data-kind="browser" type="button">
        <span class="speaker-item-icon">${speakerIconSvg}</span>
        <span class="speaker-item-info">
          <div class="speaker-item-title">Deze pc (Browser)</div>
          <div class="speaker-item-sub">Speelt af via de speakers of koptelefoon van deze computer</div>
        </span>
        ${browserActive ? `<span class="speaker-active-tag">Actief</span>` : ""}
      </button>`);

    el.speakerQuickList.innerHTML = rows.join("");
    el.speakerQuickList.querySelectorAll(".speaker-item").forEach((btn) => {
      btn.addEventListener("click", () => handleQuickSpeakerPick(btn.dataset.kind, btn.dataset.ip || "", Number(btn.dataset.port || 8009)));
    });
  }

  async function handleQuickSpeakerPick(kind, speakerIp, speakerPort = 8009) {
    const wasPlaying = isActivePlayback();
    closeSpeakerSheet();

    if (kind === "browser") {
      if (state.outputMode === "sonos" && state.sonosActive) {
        await apiPost("/api/sonos/stop").catch(() => {});
        state.sonosActive = false;
      }
      if (state.outputMode === "chromecast" && state.chromecastActive) {
        await pauseChromecastSpotify();
        await apiPost("/api/chromecast/stop").catch(() => {});
        state.chromecastActive = false;
      }
      await apiPost("/api/config", { output_mode: "browser" });
      state.config.output_mode = "browser";
      applyOutputModeUi("browser", false);
      if (wasPlaying && !state.listening) await startBrowserAudio();
      renderPlayerHero();
      return;
    }

    if (kind === "chromecast") {
      if (state.listening) await stopBrowserAudio();
      if (state.sonosActive) {
        await apiPost("/api/sonos/stop").catch(() => {});
        state.sonosActive = false;
      }
      const dev = state.chromecastDevices.find((d) => d.ip === speakerIp && Number(d.port || 8009) === Number(speakerPort));
      const prevIp = state.config.chromecast_ip;
      if (state.chromecastActive && prevIp && prevIp !== speakerIp) {
        await apiPost("/api/chromecast/stop").catch(() => {});
        state.chromecastActive = false;
      }
      const payload = { output_mode: "chromecast" };
      if (dev) {
        payload.chromecast_ip = dev.ip;
        payload.chromecast_port = Number(dev.port || 8009);
        payload.chromecast_name = dev.name;
        payload.chromecast_model = dev.model || "Chromecast";
        state.chromecastVolume = dev.volume ?? state.chromecastVolume;
      }
      await apiPost("/api/config", payload);
      Object.assign(state.config, payload);
      if (dev) el.chromecastDeviceSelect.value = `${dev.ip}:${dev.port || 8009}`;
      applyOutputModeUi("chromecast", false);

      if (wasPlaying && state.config.chromecast_ip) {
        try {
          await apiPost("/api/chromecast/start");
          state.chromecastActive = true;
          if (!isRadioMode()) {
            const res = await startOrResumeChromecastSpotify(false);
            if (!res.ok) showSpotifyNotReadyModal(res.error || "");
          }
        } catch (err) {
          showSpotifyNotReadyModal(`Kon Chromecast niet starten: ${err.message}`);
        }
      }
      renderPlayerHero();
      return;
    }

    const spk = state.sonosSpeakers.find((s) => s.ip === speakerIp);
    const prevIp = state.config.sonos_speaker_ip;
    if (state.listening) await stopBrowserAudio();
    if (state.chromecastActive) {
      await pauseChromecastSpotify();
      await apiPost("/api/chromecast/stop").catch(() => {});
      state.chromecastActive = false;
    }
    if (state.sonosActive && prevIp && prevIp !== speakerIp) {
      await apiPost("/api/sonos/stop").catch(() => {});
      state.sonosActive = false;
    }

    const payload = { output_mode: "sonos" };
    if (spk) {
      payload.sonos_speaker_ip = spk.ip;
      payload.sonos_speaker_name = spk.group_label;
      state.sonosVolume = spk.volume ?? state.sonosVolume;
    }
    await apiPost("/api/config", payload);
    Object.assign(state.config, payload);
    if (spk) {
      el.sonosSpeakerSelect.value = spk.ip;
      await loadSonosFavorites(spk.ip);
    }
    applyOutputModeUi("sonos", false);

    if (wasPlaying) {
      try {
        await apiPost("/api/sonos/start");
        state.sonosActive = true;
      } catch (err) {
        alert(`Kon Sonos niet starten: ${err.message}`);
      }
    }
    renderPlayerHero();
  }

  function openSpeakerSheet() {
    renderQuickSpeakerSheet();
    el.speakerSheetBackdrop.classList.remove("hidden");
    const isPublicWeb = Boolean(state.config.public_web_mode) || IS_ONLINE_HOST;
    if (!isPublicWeb && !state.sonosScannedOnce) discoverSonosSpeakers();
    if (!isPublicWeb && !state.chromecastScannedOnce) discoverChromecastDevices();
  }

  function closeSpeakerSheet() {
    el.speakerSheetBackdrop.classList.add("hidden");
  }

  // ---------- Prev / Next Track ----------
  async function handleNextTrack() {
    if (isRadioMode()) return;
    if (state.outputMode === "sonos") {
      const ip = state.config.sonos_speaker_ip;
      if (!ip) return;
      try {
        const res = await apiPost("/api/sonos/next", { speaker_ip: ip });
        if (res.now_playing) { state.sonosNowPlaying = res.now_playing; renderPlayerHero(); }
      } catch (_) {}
    } else if (state.outputMode === "chromecast") {
      try {
        const q = state.config.chromecast_spotify_device_id ? `?device_id=${encodeURIComponent(state.config.chromecast_spotify_device_id)}` : "";
        await spotifyApi(`/me/player/next${q}`, { method: "POST" });
        setTimeout(pollSpotifyConnectNowPlaying, 700);
      } catch (_) {}
    } else if (state.spotifyPlayer) {
      try { await state.spotifyPlayer.nextTrack(); } catch (_) {}
    }
  }

  async function handlePrevTrack() {
    if (isRadioMode()) return;
    if (state.outputMode === "sonos") {
      const ip = state.config.sonos_speaker_ip;
      if (!ip) return;
      try {
        const res = await apiPost("/api/sonos/previous", { speaker_ip: ip });
        if (res.now_playing) { state.sonosNowPlaying = res.now_playing; renderPlayerHero(); }
      } catch (_) {}
    } else if (state.outputMode === "chromecast") {
      try {
        const q = state.config.chromecast_spotify_device_id ? `?device_id=${encodeURIComponent(state.config.chromecast_spotify_device_id)}` : "";
        await spotifyApi(`/me/player/previous${q}`, { method: "POST" });
        setTimeout(pollSpotifyConnectNowPlaying, 700);
      } catch (_) {}
    } else if (state.spotifyPlayer) {
      try { await state.spotifyPlayer.previousTrack(); } catch (_) {}
    }
  }

  // ---------- Chromecast Discovery & Spotify Connect Helpers ----------
  async function discoverChromecastDevices(manualIp = "") {
    state.chromecastScannedOnce = true;
    state.isScanningChromecast = true;
    el.btnScanChromecast.textContent = "Zoeken...";
    el.btnScanChromecast.disabled = true;
    renderQuickSpeakerSheet();

    try {
      const url = manualIp ? `/api/chromecast/discover?manual_ip=${encodeURIComponent(manualIp)}` : "/api/chromecast/discover";
      const resp = await fetch(url);
      const data = await resp.json();
      const found = data.devices || [];
      if (manualIp && found.length) {
        const existing = state.chromecastDevices.filter((d) => !(d.ip === found[0].ip && Number(d.port) === Number(found[0].port)));
        state.chromecastDevices = [...existing, ...found];
      } else if (!manualIp) {
        state.chromecastDevices = found;
      }

      el.chromecastDeviceSelect.innerHTML = "";
      if (!state.chromecastDevices.length) {
        el.chromecastDeviceSelect.innerHTML = `<option value="">-- Geen Chromecasts gevonden op Wi-Fi --</option>`;
        return;
      }

      el.chromecastDeviceSelect.innerHTML = `<option value="">-- Kies een Chromecast / Google Nest --</option>`;
      for (const dev of state.chromecastDevices) {
        const opt = document.createElement("option");
        opt.value = `${dev.ip}:${dev.port || 8009}`;
        opt.textContent = `${dev.name} (${dev.model || "Chromecast"} • ${dev.ip})`;
        el.chromecastDeviceSelect.appendChild(opt);
      }

      const savedKey = state.config.chromecast_ip ? `${state.config.chromecast_ip}:${state.config.chromecast_port || 8009}` : "";
      const match =
        state.chromecastDevices.find((d) => `${d.ip}:${d.port || 8009}` === savedKey) ||
        (manualIp ? found[0] : null) ||
        state.chromecastDevices[0];
      if (match) {
        el.chromecastDeviceSelect.value = `${match.ip}:${match.port || 8009}`;
        state.chromecastVolume = match.volume ?? 50;
        if (!savedKey || manualIp) {
          const payload = {
            chromecast_ip: match.ip,
            chromecast_port: Number(match.port || 8009),
            chromecast_name: match.name,
            chromecast_model: match.model || "Chromecast",
          };
          await apiPost("/api/config", payload);
          Object.assign(state.config, payload);
          applyOutputModeUi(state.outputMode, false);
        }
      }
      if (hasSpotifyTokens()) refreshSpotifyConnectDevices();
    } catch (_) {
    } finally {
      state.isScanningChromecast = false;
      el.btnScanChromecast.textContent = "🔍 Zoek Cast";
      el.btnScanChromecast.disabled = false;
      renderQuickSpeakerSheet();
      renderPlayerHero();
    }
  }

  async function refreshSpotifyConnectDevices() {
    if (!hasSpotifyTokens()) return [];
    try {
      const data = await spotifyApi("/me/player/devices");
      const devs = (data && data.devices) || [];
      state.spotifyConnectDevices = devs;
      el.chromecastSpotifyDevSelect.innerHTML = `<option value="">-- Automatisch op naam matchen --</option>`;
      for (const d of devs) {
        const opt = document.createElement("option");
        opt.value = d.id;
        opt.textContent = `${d.name} (${d.type})${d.is_active ? " • actief" : ""}`;
        el.chromecastSpotifyDevSelect.appendChild(opt);
      }
      if (state.config.chromecast_spotify_device_id) {
        el.chromecastSpotifyDevSelect.value = state.config.chromecast_spotify_device_id;
      }
      return devs;
    } catch (_) {
      return [];
    }
  }

  function matchCastSpotifyDevice(devices) {
    const savedId = state.config.chromecast_spotify_device_id;
    const castName = (state.config.chromecast_name || "").trim().toLowerCase();
    return (
      devices.find((d) => savedId && d.id === savedId) ||
      (castName && devices.find((d) => (d.name || "").trim().toLowerCase() === castName)) ||
      (castName && devices.find((d) => (d.name || "").toLowerCase().includes(castName) || castName.includes((d.name || "").toLowerCase()))) ||
      null
    );
  }

  async function pollSpotifyConnectNowPlaying() {
    if (!hasSpotifyTokens() || isRadioMode() || state.outputMode !== "chromecast") return;
    try {
      const data = await spotifyApi("/me/player/currently-playing");
      const item = data?.item;
      if (!item) return;
      const title = item.name || "";
      const artist = (item.artists || []).map((a) => a.name).join(", ");
      const img = upgradeSpotifyArt(item.album?.images?.[0]?.url || "");
      if (item.uri) state.lastSpotifyTrackUri = item.uri;
      if (typeof data.progress_ms === "number") state.lastSpotifyPositionMs = data.progress_ms;
      const changed = title !== state.browserSpotifyNowPlaying.title || artist !== state.browserSpotifyNowPlaying.artist;
      state.browserSpotifyNowPlaying = { ...state.browserSpotifyNowPlaying, title, artist, artwork_url: img };
      renderPlayerHero();
      if (changed && title) {
        const r = await fetch(`/api/top2000/lookup?artist=${encodeURIComponent(artist)}&title=${encodeURIComponent(title)}`);
        if (r.ok) {
          const d = await r.json();
          state.browserSpotifyNowPlaying.top2000_peak = d.peak || null;
          renderPlayerHero();
        }
      }
    } catch (_) {}
  }

  async function startOrResumeChromecastSpotify(newTrack = true) {
    const token = await getValidAccessToken();
    if (!token) {
      return { ok: false, error: "Log eerst eenmalig in bij Spotify Premium in Instellingen." };
    }
    const host = state.config.chromecast_ip;
    const port = Number(state.config.chromecast_port || 8009);
    const playlistUri = el.playlistSelect.value || state.config.spotify_playlist_uri || DEFAULT_PLAYLIST_URI;

    let devices = await refreshSpotifyConnectDevices();
    let target = matchCastSpotifyDevice(devices);
    let wakeDevId = "";

    if (!target && host) {
      const wakeRes = await apiPost("/api/chromecast/wake-spotify", { host, port, access_token: token }).catch(() => ({}));
      wakeDevId = wakeRes?.device_id || "";
      for (let attempt = 0; attempt < 3; attempt++) {
        await new Promise((r) => setTimeout(r, 1200));
        devices = await refreshSpotifyConnectDevices();
        target = (wakeDevId && devices.find((d) => d.id === wakeDevId)) || matchCastSpotifyDevice(devices);
        if (target) break;
      }
    }

    const deviceId = target?.id || wakeDevId || state.config.chromecast_spotify_device_id;
    if (!deviceId) {
      return {
        ok: false,
        error: `Chromecast '${state.config.chromecast_name || host}' werd niet gevonden in Spotify Connect.`,
      };
    }

    try {
      const devIdEnc = encodeURIComponent(deviceId);
      const canResume = !newTrack && state.lastSpotifyTrackUri && state.spotifyStartedPlaylistUri === playlistUri;
      const body = canResume
        ? { context_uri: playlistUri, offset: { uri: state.lastSpotifyTrackUri }, position_ms: state.lastSpotifyPositionMs || 0 }
        : { context_uri: playlistUri };

      try {
        await spotifyApi(`/me/player/play?device_id=${devIdEnc}`, {
          method: "PUT",
          body: JSON.stringify(body),
        });
      } catch (playErr) {
        if (playErr.status === 404) {
          await spotifyApi("/me/player", {
            method: "PUT",
            body: JSON.stringify({ device_ids: [deviceId], play: false }),
          }).catch(() => {});
          await new Promise((r) => setTimeout(r, 650));
          await spotifyApi(`/me/player/play?device_id=${devIdEnc}`, {
            method: "PUT",
            body: JSON.stringify(body),
          });
        } else {
          throw playErr;
        }
      }
      state.spotifyStartedPlaylistUri = playlistUri;
      try {
        await new Promise((r) => setTimeout(r, 300));
        await spotifyApi(`/me/player/shuffle?state=true&device_id=${devIdEnc}`, { method: "PUT" });
      } catch (_) {}
      setTimeout(pollSpotifyConnectNowPlaying, 900);
      return { ok: true };
    } catch (err) {
      return { ok: false, error: formatSpotifyPlayError(err) };
    }
  }

  async function pauseChromecastSpotify() {
    if (!hasSpotifyTokens()) return;
    try {
      const cur = await spotifyApi("/me/player/currently-playing").catch(() => null);
      if (cur?.item?.uri) {
        state.lastSpotifyTrackUri = cur.item.uri;
        state.lastSpotifyPositionMs = cur.progress_ms || 0;
      }
      const devId = state.config.chromecast_spotify_device_id;
      const q = devId ? `?device_id=${encodeURIComponent(devId)}` : "";
      await spotifyApi(`/me/player/pause${q}`, { method: "PUT" }).catch(() => {});
    } catch (_) {}
  }

  // ---------- Telemetry & Config UI ----------
  function updateModeUi(mode, newsStage = "") {
    state.mode = mode;
    if (newsStage !== undefined) state.newsStage = newsStage || "";
    renderPlayerHero();
  }

  function updateStation(name) {
    if (!name || name === state.stationName) return;
    state.stationName = name;
    el.segRadioLabel.textContent = name;
  }

  function updateStreamPills(status, bufferedSeconds) {
    state.streamStatus = status || "stopped";
    const labels = {
      live: [`Stream: ${state.stationName} Live`, "live"],
      connecting: ["Stream: verbinden...", "warn"],
      reconnecting: ["Stream: herverbinden...", "warn"],
      stopped: ["Stream: gestopt", "muted"],
      error: ["Stream: fout", "warn"],
    };
    const [text, style] = labels[status] || ["Stream: onbekend", "muted"];
    el.streamPill.textContent = text;
    el.streamPill.className = `pill pill-${style}`;
    el.bufferPill.textContent = `Buffer: ${Number(bufferedSeconds || 0).toFixed(1)}s`;
    el.bufferPill.className = `pill ${bufferedSeconds >= 3 ? "pill-live" : "pill-muted"}`;
    renderPlayerHero();
  }

  function updateScoresUi(introScore, introName, outroScore, outroName, audioLevel) {
    const iPct = Math.round((introScore || 0) * 100);
    const oPct = Math.round((outroScore || 0) * 100);
    el.introScorePct.textContent = `${iPct}%`;
    el.outroScorePct.textContent = `${oPct}%`;
    el.introBar.style.width = `${iPct}%`;
    el.outroBar.style.width = `${oPct}%`;
    el.introMatchName.textContent = introName ? `Beste match: ${introName}` : "Geen intro geladen";
    el.outroMatchName.textContent = outroName ? `Beste match: ${outroName}` : "Geen outro geladen";
    el.audioLevelBar.style.width = `${Math.round((audioLevel || 0) * 100)}%`;
  }

  function updateConfigUi(cfg) {
    state.config = cfg || {};
    const introPct = Math.round((cfg.intro_threshold ?? 0.45) * 100);
    const outroPct = Math.round((cfg.outro_threshold ?? 0.48) * 100);

    el.introThreshold.value = introPct;
    el.introThresholdVal.textContent = `${introPct}%`;
    el.introThreshMarker.style.left = `${introPct}%`;
    el.outroThreshold.value = outroPct;
    el.outroThresholdVal.textContent = `${outroPct}%`;
    el.outroThreshMarker.style.left = `${outroPct}%`;

    el.delaySeconds.value = cfg.delay_seconds ?? 4.0;
    el.crossfadeSeconds.value = cfg.crossfade_seconds ?? 2.0;
    syncSafetyMinEcho(cfg.safety_timeout_minutes ?? 8.0);

    const resumeMode = !cfg.new_track_each_break;
    el.chkResumeTrack.checked = resumeMode;
    el.setupChkResumeTrack.checked = resumeMode;
    el.chkSkipNews.checked = Boolean(cfg.skip_news_and_traffic);
    el.setupChkSkipNews.checked = Boolean(cfg.skip_news_and_traffic);
    el.chkSonosDelayed.checked = cfg.sonos_use_delayed_stream !== false;

    if (cfg.spotify_client_id && !el.spotifyClientId.value) el.spotifyClientId.value = cfg.spotify_client_id;

    state.radioVolumeTarget = cfg.volume_radio ?? 0.85;
    state.spotifyVolumeTarget = cfg.volume_spotify ?? 0.8;
    el.volRadio.value = Math.round(state.radioVolumeTarget * 100);
    el.volRadioVal.textContent = `${Math.round(state.radioVolumeTarget * 100)}%`;
    el.volSpotify.value = Math.round(state.spotifyVolumeTarget * 100);
    el.volSpotifyVal.textContent = `${Math.round(state.spotifyVolumeTarget * 100)}%`;

    const isPublicWeb = Boolean(cfg.public_web_mode) || IS_ONLINE_HOST;
    el.sonosCard.classList.toggle("hidden", isPublicWeb);
    el.sonosFavoritesCard.classList.toggle("hidden", isPublicWeb);
    el.chromecastCard.classList.toggle("hidden", isPublicWeb);
    el.btnOptPickSonos.classList.toggle("hidden", isPublicWeb);
    el.btnOptPickChromecast.classList.toggle("hidden", isPublicWeb);
    applyOutputModeUi(isPublicWeb ? "browser" : cfg.output_mode || "browser", false);
    updateSettingsSummaries();
    renderSpotifyReadinessUi();
  }

  function applyOutputModeUi(mode, autoScan = true) {
    state.outputMode = mode === "sonos" ? "sonos" : mode === "chromecast" ? "chromecast" : "browser";
    const isSonos = state.outputMode === "sonos";
    const isCast = state.outputMode === "chromecast";
    el.spotifyPill.classList.toggle("hidden", isSonos);
    el.sonosPill.classList.toggle("hidden", !isSonos);
    el.chromecastPill.classList.toggle("hidden", !isCast);

    if (isSonos) {
      const spkName = state.config.sonos_speaker_name || "niet gekozen";
      el.sonosPill.textContent = `Sonos: ${spkName}`;
      el.sonosPill.className = `pill ${state.config.sonos_speaker_ip ? "pill-live" : "pill-warn"}`;
      if (autoScan && !state.sonosScannedOnce) discoverSonosSpeakers();
    }
    if (isCast) {
      const castName = state.config.chromecast_name || "niet gekozen";
      el.chromecastPill.textContent = `Cast: ${castName}`;
      el.chromecastPill.className = `pill ${state.config.chromecast_ip ? "pill-live" : "pill-warn"}`;
      if (autoScan && !state.chromecastScannedOnce) discoverChromecastDevices();
    }
    updateSettingsSummaries();
    renderSpotifyReadinessUi();
    renderPlayerHero();
  }

  async function discoverSonosSpeakers() {
    state.sonosScannedOnce = true;
    state.isScanningSonos = true;
    el.btnScanSonos.textContent = "Zoeken...";
    el.btnScanSonos.disabled = true;
    el.btnQuickScanSpeakers.textContent = "Zoeken...";
    renderQuickSpeakerSheet();

    try {
      const resp = await fetch("/api/sonos/discover");
      const data = await resp.json();
      state.sonosSpeakers = data.speakers || [];
      state.sonosLanIp = data.lan_ip || "";

      if (state.sonosLanIp) {
        el.sonosLanHint.innerHTML = `Ook te bedienen via Wi-Fi: <code>http://${escapeHtml(state.sonosLanIp)}:${data.port || 8000}</code>`;
      }

      el.sonosSpeakerSelect.innerHTML = "";
      if (!state.sonosSpeakers.length) {
        el.sonosSpeakerSelect.innerHTML = `<option value="">-- Geen Sonos-boxen gevonden op Wi-Fi --</option>`;
        return;
      }

      el.sonosSpeakerSelect.innerHTML = `<option value="">-- Kies een Sonos-kamer --</option>`;
      for (const spk of state.sonosSpeakers) {
        const opt = document.createElement("option");
        opt.value = spk.ip;
        opt.textContent = `${spk.group_label} (${spk.ip})`;
        el.sonosSpeakerSelect.appendChild(opt);
      }

      const savedIp = state.config.sonos_speaker_ip;
      const match = state.sonosSpeakers.find((s) => s.ip === savedIp) || state.sonosSpeakers[0];
      if (match) {
        el.sonosSpeakerSelect.value = match.ip;
        state.sonosVolume = match.volume ?? 25;
        if (!savedIp) {
          await apiPost("/api/config", { sonos_speaker_ip: match.ip, sonos_speaker_name: match.group_label });
          state.config.sonos_speaker_ip = match.ip;
          state.config.sonos_speaker_name = match.group_label;
          applyOutputModeUi(state.outputMode, false);
        }
        await loadSonosFavorites(match.ip);
      }
    } catch (_) {
    } finally {
      state.isScanningSonos = false;
      el.btnScanSonos.textContent = "🔍 Zoek boxen";
      el.btnScanSonos.disabled = false;
      el.btnQuickScanSpeakers.textContent = "↻ Ververs";
      renderQuickSpeakerSheet();
      renderPlayerHero();
    }
  }

  async function loadSonosFavorites(speakerIp) {
    if (!speakerIp) return;
    el.sonosFavoriteSelect.innerHTML = `<option value="">-- Favorieten laden... --</option>`;
    try {
      const resp = await fetch(`/api/sonos/favorites?speaker_ip=${encodeURIComponent(speakerIp)}`);
      const data = await resp.json();
      state.sonosFavorites = data.favorites || [];
      el.sonosFavoriteSelect.innerHTML = `<option value="">-- Kies een Sonos Favoriet (Spotify) --</option>`;

      const sorted = [...state.sonosFavorites].sort((a, b) => Number(b.is_spotify) - Number(a.is_spotify));
      for (const fav of sorted) {
        const opt = document.createElement("option");
        opt.value = fav.title;
        opt.textContent = fav.is_spotify ? `🎵 ${fav.title} (Spotify)` : fav.title;
        el.sonosFavoriteSelect.appendChild(opt);
      }

      const savedTitle = state.config.sonos_favorite_title;
      const match = sorted.find((f) => f.title === savedTitle) || sorted.find((f) => f.is_spotify);
      if (match) {
        el.sonosFavoriteSelect.value = match.title;
        if (!savedTitle) {
          await apiPost("/api/config", { sonos_favorite_title: match.title });
          state.config.sonos_favorite_title = match.title;
          updateSettingsSummaries();
          renderPlayerHero();
        }
      }
    } catch (_) {
      el.sonosFavoriteSelect.innerHTML = `<option value="">-- Fout bij laden favorieten --</option>`;
    }
  }

  function renderJingles(jingles) {
    if (!jingles) return;
    const intros = jingles.intro || [], outros = jingles.outro || [];
    el.introCount.textContent = intros.length;
    el.outroCount.textContent = outros.length;
    el.introList.innerHTML = intros.length
      ? intros.map((j) => `<li><span>${escapeHtml(j.name)}</span><span class="dur">${j.duration_seconds}s</span></li>`).join("")
      : `<li><span>Geen bestanden</span></li>`;
    el.outroList.innerHTML = outros.length
      ? outros.map((j) => `<li><span>${escapeHtml(j.name)}</span><span class="dur">${j.duration_seconds}s</span></li>`).join("")
      : `<li><span>Geen bestanden</span></li>`;
    if (jingles.errors && jingles.errors.length) {
      el.jingleErrors.textContent = `Let op: ${jingles.errors.join(" | ")}`;
      el.jingleErrors.classList.remove("hidden");
    } else {
      el.jingleErrors.classList.add("hidden");
    }
  }

  function renderEvents(events) {
    if (!events) return;
    el.eventLog.innerHTML = events
      .map((ev) => `<li class="event-${escapeHtml(ev.type || "info")}"><span class="event-time">${escapeHtml(ev.time)}</span><span>${escapeHtml(ev.message)}</span></li>`)
      .join("");
  }

  function prependEvent(ev) {
    if (!ev) return;
    const li = document.createElement("li");
    li.className = `event-${ev.type || "info"}`;
    li.innerHTML = `<span class="event-time">${escapeHtml(ev.time)}</span><span>${escapeHtml(ev.message)}</span>`;
    el.eventLog.prepend(li);
    while (el.eventLog.children.length > 100) el.eventLog.removeChild(el.eventLog.lastChild);
  }

  function renderStats(stats) {
    if (!stats) return;
    const blocks = stats.blocks_skipped ?? 0;
    const sec = stats.total_commercial_seconds ?? 0;
    el.statBlocks.textContent = String(blocks);
    el.statTime.textContent = formatDuration(sec);
    el.sumLogbookLabel.textContent = `${blocks} blokken • ${Math.floor(sec / 60)}m reclame overgeslagen`;
  }

  function drawScoreChart() {
    if (el.optionsOverlay.classList.contains("hidden") || state.activeOptSub !== "detector") return;
    const canvas = el.scoreChart;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    for (const frac of [0.25, 0.5, 0.75]) {
      const y = h - frac * h;
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
    }

    const introTh = Number(el.introThreshold.value) / 100;
    const outroTh = Number(el.outroThreshold.value) / 100;
    ctx.save();
    ctx.setLineDash([5, 5]);
    ctx.strokeStyle = "rgba(255, 91, 102, 0.55)";
    ctx.beginPath(); ctx.moveTo(0, h - introTh * h); ctx.lineTo(w, h - introTh * h); ctx.stroke();
    ctx.strokeStyle = "rgba(53, 208, 127, 0.55)";
    ctx.beginPath(); ctx.moveTo(0, h - outroTh * h); ctx.lineTo(w, h - outroTh * h); ctx.stroke();
    ctx.restore();

    const hist = state.history;
    if (hist.length < 2) return;
    const stepX = w / 149;
    const startX = w - (hist.length - 1) * stepX;

    function drawSeries(key, color) {
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.beginPath();
      for (let i = 0; i < hist.length; i++) {
        const x = startX + i * stepX;
        const val = Math.max(0, Math.min(1, hist[i][key] || 0));
        const y = h - val * (h - 8) - 4;
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      }
      ctx.stroke();
    }
    drawSeries("intro", "#ff5b66");
    drawSeries("outro", "#35d07f");
  }

  // ---------- WebSocket ----------
  function connectWebSocket() {
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws`);
    state.ws = ws;

    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.type === "state") {
        state.sonosActive = Boolean(msg.sonos_active);
        state.chromecastActive = Boolean(msg.chromecast_active);
        if (msg.radio_now_playing) state.radioNowPlaying = msg.radio_now_playing;
        if (msg.sonos_now_playing) state.sonosNowPlaying = msg.sonos_now_playing;
        updateStation(msg.station_name);
        updateConfigUi(msg.config);
        updateModeUi(msg.mode, msg.news_stage);
        updateStreamPills(msg.stream_status, msg.buffered_seconds);
        updateScoresUi(msg.intro_score, msg.intro_name, msg.outro_score, msg.outro_name, msg.audio_level);
        renderJingles(msg.jingles);
        renderEvents(msg.events);
        renderStats(msg.stats);
        state.history = msg.history || [];
        drawScoreChart();
        if (state.outputMode === "sonos" && !state.sonosScannedOnce) discoverSonosSpeakers();
        if (state.outputMode === "chromecast" && !state.chromecastScannedOnce) discoverChromecastDevices();
      } else if (msg.type === "now_playing") {
        if (msg.radio_now_playing) state.radioNowPlaying = msg.radio_now_playing;
        if (msg.sonos_now_playing) state.sonosNowPlaying = msg.sonos_now_playing;
        renderPlayerHero();
        if (!el.top2000Overlay.classList.contains("hidden")) renderTop2000List();
      } else if (msg.type === "tick") {
        if (typeof msg.sonos_active === "boolean" && msg.sonos_active !== state.sonosActive) state.sonosActive = msg.sonos_active;
        if (typeof msg.chromecast_active === "boolean" && msg.chromecast_active !== state.chromecastActive) state.chromecastActive = msg.chromecast_active;
        updateStation(msg.station_name);
        updateModeUi(msg.mode, msg.news_stage);
        updateStreamPills(msg.stream_status, msg.buffered_seconds);
        updateScoresUi(msg.intro_score, msg.intro_name, msg.outro_score, msg.outro_name, msg.audio_level);
        renderStats(msg.stats);
        if (msg.point) {
          state.history.push(msg.point);
          if (state.history.length > 150) state.history.shift();
          drawScoreChart();
        }
      } else if (msg.type === "switch") {
        updateModeUi(msg.mode, "");
        prependEvent(msg.event);
        executeAudioSwitch(msg.mode, msg.fade_start_delay_ms || 0, msg.crossfade_ms || 2000, msg.new_track !== false);
      } else if (msg.type === "event") {
        prependEvent(msg.event);
      } else if (msg.type === "config" && msg.config) {
        // Sent after every config change (MQTT, another tab); public_web_mode is only in the snapshot.
        updateConfigUi({ ...msg.config, public_web_mode: state.config.public_web_mode });
      }
    };

    ws.onclose = () => {
      updateStreamPills("reconnecting", 0);
      setTimeout(connectWebSocket, 2000);
    };
  }

  // ---------- Event Listeners ----------
  el.btnSegRadio.addEventListener("click", async () => { if (!isRadioMode()) await apiPost("/api/mode", { mode: "radio" }); });
  el.btnSegSpotify.addEventListener("click", async () => {
    if (!isRadioMode()) return;
    if (state.outputMode === "browser") {
      if (state.spotifyPlayer && typeof state.spotifyPlayer.activateElement === "function") {
        state.spotifyPlayer.activateElement().catch(() => {});
      }
      if (!state.spotifyDeviceId && state.spotifyStatus !== "connecting") {
        showSpotifyNotReadyModal();
        return;
      }
    } else if (state.outputMode === "sonos" && (!state.config.sonos_speaker_ip || !state.config.sonos_favorite_title)) {
      showSpotifyNotReadyModal();
      return;
    } else if (state.outputMode === "chromecast" && (!state.config.chromecast_ip || !hasSpotifyTokens())) {
      showSpotifyNotReadyModal();
      return;
    }
    await apiPost("/api/mode", { mode: "manual_spotify" });
  });
  el.btnStartStop.addEventListener("click", toggleListening);
  el.btnNextTrack.addEventListener("click", handleNextTrack);
  el.btnPrevTrack.addEventListener("click", handlePrevTrack);
  el.btnOpenTop2000.addEventListener("click", openTop2000Overlay);

  el.btnSpotifyNoticeAction.addEventListener("click", () => {
    const target = el.btnSpotifyNoticeAction.dataset.targetSub || "playlist";
    if (target === "loopback") {
      const port = window.location.port || "8000";
      window.location.href = `http://127.0.0.1:${port}${window.location.pathname}${window.location.search}`;
      return;
    }
    openOptionsOverlay(target);
  });

  el.btnSpotifyModalClose.addEventListener("click", closeSpotifyModal);
  el.spotifyModalBackdrop.addEventListener("click", (e) => { if (e.target === el.spotifyModalBackdrop) closeSpotifyModal(); });
  el.btnSpotifyModalGo.addEventListener("click", () => {
    const target = state.spotifyModalTargetSub || "playlist";
    closeSpotifyModal();
    if (target === "loopback") {
      const port = window.location.port || "8000";
      window.location.href = `http://127.0.0.1:${port}${window.location.pathname}${window.location.search}`;
      return;
    }
    openOptionsOverlay(target);
  });

  // Top 2000 overlay listeners
  el.btnCloseTop2000.addEventListener("click", closeTop2000Overlay);
  el.btnToggleT2kSearch.addEventListener("click", () => {
    state.t2kSearchOpen = !state.t2kSearchOpen;
    el.btnToggleT2kSearch.classList.toggle("active", state.t2kSearchOpen);
    el.t2kSearchWrap.classList.toggle("hidden", !state.t2kSearchOpen);
    if (state.t2kSearchOpen) {
      el.t2kSearchInput.focus();
    } else {
      state.t2kSearchQuery = "";
      el.t2kSearchInput.value = "";
    }
    renderTop2000List();
  });
  el.t2kSearchInput.addEventListener("input", () => {
    state.t2kSearchQuery = el.t2kSearchInput.value;
    renderTop2000List();
  });

  // Main Volume Slider
  el.volMain.addEventListener("input", () => {
    const pct = Number(el.volMain.value);
    el.volMainVal.textContent = `${pct}%`;
    if (state.outputMode === "sonos") {
      state.sonosVolume = pct;
    } else if (state.outputMode === "chromecast") {
      state.chromecastVolume = pct;
    } else if (isRadioMode()) {
      state.radioVolumeTarget = pct / 100;
      el.volRadio.value = pct;
      el.volRadioVal.textContent = `${pct}%`;
      if (state.listening) applyVolumes(state.radioVolumeTarget, state.currentSpotifyVol);
    } else {
      state.spotifyVolumeTarget = pct / 100;
      el.volSpotify.value = pct;
      el.volSpotifyVal.textContent = `${pct}%`;
      if (state.listening) applyVolumes(state.currentRadioVol, state.spotifyVolumeTarget);
    }
  });
  el.volMain.addEventListener("change", async () => {
    const pct = Number(el.volMain.value);
    if (state.outputMode === "sonos") {
      const ip = state.config.sonos_speaker_ip;
      if (ip) await apiPost("/api/sonos/volume", { speaker_ip: ip, volume: pct }).catch(() => {});
    } else if (state.outputMode === "chromecast") {
      const host = state.config.chromecast_ip;
      const port = Number(state.config.chromecast_port || 8009);
      if (host) await apiPost("/api/chromecast/volume", { host, port, volume: pct }).catch(() => {});
    } else if (isRadioMode()) {
      await apiPost("/api/config", { volume_radio: state.radioVolumeTarget });
    } else {
      await apiPost("/api/config", { volume_spotify: state.spotifyVolumeTarget });
    }
  });

  // Speaker Sheet & Instellingen B
  el.btnOpenSpeakers.addEventListener("click", openSpeakerSheet);
  el.speakerSheetBackdrop.addEventListener("click", (e) => { if (e.target === el.speakerSheetBackdrop) closeSpeakerSheet(); });
  el.btnQuickScanSpeakers.addEventListener("click", () => {
    discoverSonosSpeakers();
    discoverChromecastDevices();
  });
  el.btnSheetOpenOptions.addEventListener("click", () => { closeSpeakerSheet(); openOptionsOverlay(null); });

  el.btnOpenOptions.addEventListener("click", () => openOptionsOverlay(null));
  el.btnOptionsBack.addEventListener("click", () => {
    if (state.activeOptSub !== null) showOptionsSubPage(null);
    else closeOptionsOverlay();
  });

  el.navOptPlaylist.addEventListener("click", () => showOptionsSubPage("playlist"));
  el.navOptSpeaker.addEventListener("click", () => {
    showOptionsSubPage("speaker");
    const isPublicWeb = Boolean(state.config.public_web_mode) || IS_ONLINE_HOST;
    if (!isPublicWeb && !state.sonosScannedOnce) discoverSonosSpeakers();
    if (!isPublicWeb && !state.chromecastScannedOnce) discoverChromecastDevices();
    if (hasSpotifyTokens()) refreshSpotifyConnectDevices();
  });
  el.navOptTiming.addEventListener("click", () => showOptionsSubPage("timing"));
  el.navOptDetector.addEventListener("click", () => showOptionsSubPage("detector"));
  el.navOptLogbook.addEventListener("click", () => showOptionsSubPage("logbook"));
  el.btnReopenSetup.addEventListener("click", () => { closeOptionsOverlay(); openSetupOverlay(); });

  el.btnOptPickBrowser.addEventListener("click", () => handleQuickSpeakerPick("browser", ""));
  el.btnOptPickSonos.addEventListener("click", () => handleQuickSpeakerPick("sonos", state.config.sonos_speaker_ip || ""));
  el.btnOptPickChromecast.addEventListener("click", () =>
    handleQuickSpeakerPick("chromecast", state.config.chromecast_ip || "", Number(state.config.chromecast_port || 8009))
  );

  el.btnScanChromecast.addEventListener("click", () => discoverChromecastDevices(""));
  el.btnProbeChromecastIp.addEventListener("click", () => {
    const ip = (el.chromecastManualIp.value || "").trim();
    if (ip) discoverChromecastDevices(ip);
  });
  el.chromecastDeviceSelect.addEventListener("change", async () => {
    const val = el.chromecastDeviceSelect.value;
    if (!val) return;
    const [ip, portStr] = val.split(":");
    const port = Number(portStr || 8009);
    const dev = state.chromecastDevices.find((d) => d.ip === ip && Number(d.port || 8009) === port);
    const payload = {
      chromecast_ip: ip,
      chromecast_port: port,
      chromecast_name: dev ? dev.name : ip,
      chromecast_model: dev ? dev.model || "Chromecast" : "Chromecast",
    };
    await apiPost("/api/config", payload);
    Object.assign(state.config, payload);
    if (dev) state.chromecastVolume = dev.volume ?? state.chromecastVolume;
    applyOutputModeUi(state.outputMode, false);
  });
  el.btnRefreshCastSpotifyDevs.addEventListener("click", refreshSpotifyConnectDevices);
  el.chromecastSpotifyDevSelect.addEventListener("change", async () => {
    const id = el.chromecastSpotifyDevSelect.value;
    const dev = state.spotifyConnectDevices.find((d) => d.id === id);
    const payload = {
      chromecast_spotify_device_id: id,
      chromecast_spotify_device_name: dev ? dev.name : "",
    };
    await apiPost("/api/config", payload);
    Object.assign(state.config, payload);
  });

  // Setup C listeners
  el.btnSetupSkip.addEventListener("click", finishSetupOverlay);
  el.btnSetupPrev.addEventListener("click", () => { if (state.setupStep > 0) { state.setupStep -= 1; renderSetupStep(); } });
  el.btnSetupNext.addEventListener("click", () => {
    if (state.setupStep < 3) { state.setupStep += 1; renderSetupStep(); }
    else finishSetupOverlay();
  });
  el.setupCardSonos.addEventListener("click", async () => {
    await apiPost("/api/config", { output_mode: "sonos" });
    state.config.output_mode = "sonos";
    applyOutputModeUi("sonos", true);
    renderSetupStep();
  });
  el.setupCardChromecast.addEventListener("click", async () => {
    await apiPost("/api/config", { output_mode: "chromecast" });
    state.config.output_mode = "chromecast";
    applyOutputModeUi("chromecast", true);
    renderSetupStep();
  });
  el.setupCardBrowser.addEventListener("click", async () => {
    await apiPost("/api/config", { output_mode: "browser" });
    state.config.output_mode = "browser";
    applyOutputModeUi("browser", false);
    renderSetupStep();
  });
  el.btnSetupOpenMusicConfig.addEventListener("click", () => {
    finishSetupOverlay();
    openOptionsOverlay(state.outputMode === "sonos" || state.outputMode === "chromecast" ? "speaker" : "playlist");
  });
  el.setupChkSkipNews.addEventListener("change", () => {
    el.chkSkipNews.checked = el.setupChkSkipNews.checked;
    apiPost("/api/config", { skip_news_and_traffic: el.setupChkSkipNews.checked });
  });
  el.setupChkResumeTrack.addEventListener("change", () => {
    el.chkResumeTrack.checked = el.setupChkResumeTrack.checked;
    apiPost("/api/config", { new_track_each_break: !el.setupChkResumeTrack.checked });
  });
  el.setupSafetySlider.addEventListener("input", () => syncSafetyMinEcho(el.setupSafetySlider.value));
  el.setupSafetySlider.addEventListener("change", () => {
    const v = Number(el.setupSafetySlider.value);
    state.config.safety_timeout_minutes = v;
    apiPost("/api/config", { safety_timeout_minutes: v });
  });

  // Escape key closes overlays cleanly
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!el.spotifyModalBackdrop.classList.contains("hidden")) closeSpotifyModal();
    else if (!el.speakerSheetBackdrop.classList.contains("hidden")) closeSpeakerSheet();
    else if (!el.top2000Overlay.classList.contains("hidden")) closeTop2000Overlay();
    else if (!el.setupOverlay.classList.contains("hidden")) finishSetupOverlay();
    else if (!el.optionsOverlay.classList.contains("hidden")) {
      if (state.activeOptSub !== null) showOptionsSubPage(null);
      else closeOptionsOverlay();
    }
  });

  // Settings & Detector listeners
  el.btnSimIntro.addEventListener("click", () => apiPost("/api/simulate/intro"));
  el.btnSimOutro.addEventListener("click", () => apiPost("/api/simulate/outro"));

  el.safetyMinutesSlider.addEventListener("input", () => syncSafetyMinEcho(el.safetyMinutesSlider.value));
  el.safetyMinutesSlider.addEventListener("change", () => {
    const v = Number(el.safetyMinutesSlider.value);
    state.config.safety_timeout_minutes = v;
    apiPost("/api/config", { safety_timeout_minutes: v });
  });

  el.volRadio.addEventListener("input", () => {
    const val = Number(el.volRadio.value) / 100;
    state.radioVolumeTarget = val;
    el.volRadioVal.textContent = `${el.volRadio.value}%`;
    if (state.listening && isRadioMode()) applyVolumes(val, state.currentSpotifyVol);
    syncMainVolumeSlider();
  });
  el.volRadio.addEventListener("change", () => apiPost("/api/config", { volume_radio: state.radioVolumeTarget }));

  el.volSpotify.addEventListener("input", () => {
    const val = Number(el.volSpotify.value) / 100;
    state.spotifyVolumeTarget = val;
    el.volSpotifyVal.textContent = `${el.volSpotify.value}%`;
    if (state.listening && !isRadioMode()) applyVolumes(state.currentRadioVol, val);
    syncMainVolumeSlider();
  });
  el.volSpotify.addEventListener("change", () => apiPost("/api/config", { volume_spotify: state.spotifyVolumeTarget }));

  el.introThreshold.addEventListener("input", () => {
    el.introThresholdVal.textContent = `${el.introThreshold.value}%`;
    el.introThreshMarker.style.left = `${el.introThreshold.value}%`;
    state.config.intro_threshold = Number(el.introThreshold.value) / 100;
    updateSettingsSummaries();
    drawScoreChart();
  });
  el.introThreshold.addEventListener("change", () => apiPost("/api/config", { intro_threshold: Number(el.introThreshold.value) / 100 }));

  el.outroThreshold.addEventListener("input", () => {
    el.outroThresholdVal.textContent = `${el.outroThreshold.value}%`;
    el.outroThreshMarker.style.left = `${el.outroThreshold.value}%`;
    state.config.outro_threshold = Number(el.outroThreshold.value) / 100;
    updateSettingsSummaries();
    drawScoreChart();
  });
  el.outroThreshold.addEventListener("change", () => apiPost("/api/config", { outro_threshold: Number(el.outroThreshold.value) / 100 }));

  el.btnSaveSettings.addEventListener("click", async () => {
    const d = Number(el.delaySeconds.value);
    const cf = Number(el.crossfadeSeconds.value);
    const sm = Number(el.safetyMinutesSlider.value);
    await apiPost("/api/config", { delay_seconds: d, crossfade_seconds: cf, safety_timeout_minutes: sm });
    state.config.delay_seconds = d;
    state.config.crossfade_seconds = cf;
    state.config.safety_timeout_minutes = sm;
    updateSettingsSummaries();
    el.btnSaveSettings.textContent = "✓ Opgeslagen";
    setTimeout(() => (el.btnSaveSettings.textContent = "Instellingen opslaan"), 1500);
  });

  el.chkResumeTrack.addEventListener("change", () => {
    el.setupChkResumeTrack.checked = el.chkResumeTrack.checked;
    apiPost("/api/config", { new_track_each_break: !el.chkResumeTrack.checked });
  });
  el.chkSkipNews.addEventListener("change", () => {
    el.setupChkSkipNews.checked = el.chkSkipNews.checked;
    apiPost("/api/config", { skip_news_and_traffic: el.chkSkipNews.checked });
  });

  el.btnScanSonos.addEventListener("click", discoverSonosSpeakers);
  el.sonosSpeakerSelect.addEventListener("change", async () => {
    const ip = el.sonosSpeakerSelect.value;
    const spk = state.sonosSpeakers.find((s) => s.ip === ip);
    const name = spk ? spk.group_label : "";
    await apiPost("/api/config", { sonos_speaker_ip: ip, sonos_speaker_name: name });
    state.config.sonos_speaker_ip = ip;
    state.config.sonos_speaker_name = name;
    if (spk) state.sonosVolume = spk.volume ?? state.sonosVolume;
    applyOutputModeUi(state.outputMode, false);
    if (ip) await loadSonosFavorites(ip);
  });
  el.btnRefreshSonosFavs.addEventListener("click", () => {
    const ip = el.sonosSpeakerSelect.value || state.config.sonos_speaker_ip;
    if (ip) loadSonosFavorites(ip);
  });
  el.sonosFavoriteSelect.addEventListener("change", async () => {
    const title = el.sonosFavoriteSelect.value;
    await apiPost("/api/config", { sonos_favorite_title: title });
    state.config.sonos_favorite_title = title;
    updateSettingsSummaries();
    renderSpotifyReadinessUi();
    renderPlayerHero();
  });
  el.chkSonosDelayed.addEventListener("change", () => apiPost("/api/config", { sonos_use_delayed_stream: el.chkSonosDelayed.checked }));

  el.btnReloadJingles.addEventListener("click", async () => {
    el.btnReloadJingles.textContent = "Herladen...";
    try {
      const res = await apiPost("/api/jingles/reload");
      renderJingles(res.jingles);
    } finally {
      el.btnReloadJingles.textContent = "↻ Herlaad";
    }
  });

  el.btnSpotifyHelp.addEventListener("click", () => { el.spotifyGuide.open = !el.spotifyGuide.open; });
  el.btnCopyRedirect.addEventListener("click", async () => {
    await navigator.clipboard.writeText(REDIRECT_URI);
    el.btnCopyRedirect.textContent = "Gekopieerd!";
    setTimeout(() => (el.btnCopyRedirect.textContent = "Kopieer"), 1500);
  });
  el.spotifyClientId.addEventListener("input", renderSpotifyReadinessUi);
  el.btnSaveClientId.addEventListener("click", async () => {
    const cid = el.spotifyClientId.value.trim();
    localStorage.setItem("sp_client_id", cid);
    await apiPost("/api/config", { spotify_client_id: cid });
    state.config.spotify_client_id = cid;
    renderSpotifyReadinessUi();
    el.btnSaveClientId.textContent = "✓ Opgeslagen";
    setTimeout(() => (el.btnSaveClientId.textContent = "Opslaan"), 1500);
  });
  el.btnSpotifyLogin.addEventListener("click", startSpotifyLogin);
  el.btnTestSpotify.addEventListener("click", async () => {
    if (state.spotifyPlayer && typeof state.spotifyPlayer.activateElement === "function") {
      state.spotifyPlayer.activateElement().catch(() => {});
    }
    if (!state.spotifyDeviceId && state.spotifyStatus !== "connecting") {
      showSpotifyNotReadyModal();
      return;
    }
    closeOptionsOverlay();
    if (isRadioMode()) {
      await apiPost("/api/mode", { mode: "manual_spotify" }).catch(() => {});
      state.mode = "manual_spotify";
      if (!state.listening) await startBrowserAudio();
    } else if (!state.listening) {
      await startBrowserAudio();
    } else {
      const res = await startOrResumeSpotifyPlayback(false);
      if (res && res.ok) animateCrossfade(true, 600);
      else showSpotifyNotReadyModal(res?.error || "");
    }
    renderPlayerHero();
  });
  el.btnSpotifyLogout.addEventListener("click", () => {
    clearTokens();
    if (state.spotifyPlayer) { state.spotifyPlayer.disconnect(); state.spotifyPlayer = null; state.spotifyDeviceId = null; }
    state.spotifyStartedPlaylistUri = null;
    updateSpotifyUiDisconnected();
  });
  el.playlistSelect.addEventListener("change", async () => {
    const uri = el.playlistSelect.value;
    const name = el.playlistSelect.options[el.playlistSelect.selectedIndex]?.textContent || "";
    state.spotifyStartedPlaylistUri = null;
    localStorage.setItem("user_playlist_uri", uri);
    localStorage.setItem("user_playlist_name", name);
    updateSettingsSummaries();
    if (!IS_ONLINE_HOST && !state.config.public_web_mode) {
      await apiPost("/api/config", { spotify_playlist_uri: uri, spotify_playlist_name: name });
    }
  });
  el.btnRefreshPlaylists.addEventListener("click", loadSpotifyPlaylists);
  el.btnUsePlaylistUrl.addEventListener("click", async () => {
    const uri = parseSpotifyPlaylistUri(el.playlistUrlInput.value);
    if (!uri) { alert("Plak een geldige Spotify afspeellijst-link (https://open.spotify.com/playlist/...)."); return; }
    state.spotifyStartedPlaylistUri = null;
    await apiPost("/api/config", { spotify_playlist_uri: uri, spotify_playlist_name: "Gekozen via link" });
    await loadSpotifyPlaylists();
    el.playlistSelect.value = uri;
    el.playlistUrlInput.value = "";
  });

  // ---------- Boot ----------
  async function boot() {
    try {
      const resp = await fetch("/api/config");
      if (resp.ok) updateConfigUi(await resp.json());
    } catch (_) {}

    await handleSpotifyCallbackIfPresent();
    bootConfigLoaded = true;
    connectWebSocket();
    await initSpotifyPlayerIfLoggedIn();
    renderSpotifyReadinessUi();
    renderPlayerHero();

    // Show Setup C automatically on very first visit
    if (localStorage.getItem("top2000_web_setup_done") !== "1") {
      openSetupOverlay();
    }
  }

  boot();
})();
