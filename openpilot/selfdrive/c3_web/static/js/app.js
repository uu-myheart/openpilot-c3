(function () {
  'use strict';

  var state = {
    connected: false,
    applyingQuality: false,
    quality: null,
    options: []
  };

  var connectButton = document.getElementById('btn-live-connect');
  var disconnectButton = document.getElementById('btn-live-disconnect');
  var qualityOptions = document.getElementById('quality-options');
  var serviceDot = document.getElementById('service-dot');
  var serviceStatus = document.getElementById('service-status');
  var toastElement = document.getElementById('toast');
  var toastTimer = null;

  function websocketUrl(camera) {
    var protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return protocol + '//' + window.location.host + '/api/live/' + camera + '/ws';
  }

  function showToast(message) {
    window.clearTimeout(toastTimer);
    toastElement.textContent = message;
    toastElement.classList.remove('hidden');
    toastTimer = window.setTimeout(function () {
      toastElement.classList.add('hidden');
    }, 2600);
  }

  function setServiceStatus(ok) {
    serviceDot.className = ok
      ? 'h-2 w-2 rounded-full bg-emerald-500 shadow-[0_0_0_4px_rgba(16,185,129,0.12)]'
      : 'h-2 w-2 rounded-full bg-rose-500 shadow-[0_0_0_4px_rgba(244,63,94,0.12)]';
    serviceStatus.textContent = ok ? '服务在线' : '服务离线';
  }

  function checkHealth() {
    fetch('/health', { cache: 'no-store' })
      .then(function (response) { setServiceStatus(response.ok); })
      .catch(function () { setServiceStatus(false); });
  }

  function CameraStream(name, prefix) {
    this.name = name;
    this.image = document.getElementById('cam-' + prefix + '-img');
    this.placeholder = document.getElementById('cam-' + prefix + '-placeholder');
    this.indicator = document.getElementById('cam-' + prefix + '-indicator');
    this.status = document.getElementById('cam-' + prefix + '-status');
    this.socket = null;
    this.objectUrl = null;
    this.reconnectTimer = null;
    this.frames = 0;
    this.fpsStartedAt = 0;
    this.wanted = false;
  }

  CameraStream.prototype.setState = function (mode, label) {
    var classes = {
      idle: 'h-2.5 w-2.5 rounded-full bg-slate-300',
      connecting: 'h-2.5 w-2.5 animate-pulse rounded-full bg-amber-400',
      live: 'h-2.5 w-2.5 rounded-full bg-emerald-500 shadow-[0_0_0_4px_rgba(16,185,129,0.12)]',
      error: 'h-2.5 w-2.5 rounded-full bg-rose-500'
    };
    this.indicator.className = classes[mode] || classes.idle;
    this.status.textContent = label;
    this.status.className = mode === 'error'
      ? 'font-mono text-[11px] text-rose-500'
      : 'font-mono text-[11px] text-slate-400';
  };

  CameraStream.prototype.connect = function () {
    var self = this;
    self.wanted = true;
    window.clearTimeout(self.reconnectTimer);
    if (self.socket && (self.socket.readyState === WebSocket.OPEN || self.socket.readyState === WebSocket.CONNECTING)) return;

    self.setState('connecting', '连接中');
    self.frames = 0;
    self.fpsStartedAt = performance.now();
    self.socket = new WebSocket(websocketUrl(self.name));
    self.socket.binaryType = 'blob';

    self.socket.onmessage = function (event) {
      if (self.objectUrl) URL.revokeObjectURL(self.objectUrl);
      self.objectUrl = URL.createObjectURL(event.data);
      self.image.src = self.objectUrl;
      self.image.classList.add('is-visible');
      self.placeholder.classList.add('is-hidden');
      self.frames += 1;

      var elapsed = (performance.now() - self.fpsStartedAt) / 1000;
      if (elapsed >= 1) {
        self.setState('live', Math.round(self.frames / elapsed) + ' FPS');
        self.frames = 0;
        self.fpsStartedAt = performance.now();
      }
    };

    self.socket.onerror = function () {
      self.setState('error', '连接失败');
    };

    self.socket.onclose = function () {
      self.socket = null;
      if (self.wanted && state.connected && !document.hidden) {
        self.setState('connecting', '重新连接');
        self.reconnectTimer = window.setTimeout(function () { self.connect(); }, 1500);
      } else if (!self.wanted) {
        self.setState('idle', '未连接');
      }
    };
  };

  CameraStream.prototype.disconnect = function () {
    this.wanted = false;
    window.clearTimeout(this.reconnectTimer);
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
    if (this.objectUrl) {
      URL.revokeObjectURL(this.objectUrl);
      this.objectUrl = null;
    }
    this.image.removeAttribute('src');
    this.image.classList.remove('is-visible');
    this.placeholder.classList.remove('is-hidden');
    this.setState('idle', '未连接');
  };

  var streams = [
    new CameraStream('road', 'road'),
    new CameraStream('driver', 'driver'),
    new CameraStream('wide_road', 'wide-road')
  ];

  function updateButtons() {
    connectButton.disabled = state.connected || state.applyingQuality;
    disconnectButton.disabled = !state.connected || state.applyingQuality;
  }

  function connectAll() {
    if (state.connected) return;
    state.connected = true;
    updateButtons();
    streams.forEach(function (stream) { stream.connect(); });
  }

  function disconnectAll() {
    state.connected = false;
    updateButtons();
    streams.forEach(function (stream) { stream.disconnect(); });
  }

  function renderQualityOptions() {
    if (!state.options.length) {
      qualityOptions.innerHTML = '<span class="px-3 py-2 text-xs text-slate-400">不可用</span>';
      return;
    }

    qualityOptions.innerHTML = state.options.map(function (option) {
      var active = option.preset === state.quality;
      var classes = 'quality-button' + (active ? ' is-active' : '');
      return '<button type="button" class="' + classes + '" data-quality="' + option.preset + '" role="radio" aria-checked="' + active + '"' + (state.applyingQuality ? ' disabled' : '') + '>' + option.label + '</button>';
    }).join('');

    qualityOptions.querySelectorAll('[data-quality]').forEach(function (button) {
      button.addEventListener('click', function () {
        applyQuality(button.getAttribute('data-quality'));
      });
    });
  }

  function loadQuality() {
    fetch('/api/live/config', { cache: 'no-store' })
      .then(function (response) {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.json();
      })
      .then(function (data) {
        state.options = Array.isArray(data.options) ? data.options : [];
        state.quality = data.selected;
        renderQualityOptions();
      })
      .catch(function () {
        qualityOptions.innerHTML = '<span class="px-3 py-2 text-xs text-rose-500">加载失败</span>';
      });
  }

  function applyQuality(preset) {
    if (!preset || preset === state.quality || state.applyingQuality) return;
    var reconnect = state.connected;
    if (reconnect) disconnectAll();
    state.applyingQuality = true;
    updateButtons();
    renderQualityOptions();

    window.setTimeout(function () {
      fetch('/api/live/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preset: preset })
      })
        .then(function (response) {
          if (!response.ok) throw new Error('HTTP ' + response.status);
          return response.json();
        })
        .then(function (data) {
          state.quality = data.selected || preset;
          showToast('画质已切换');
        })
        .catch(function () {
          showToast('画质切换失败');
        })
        .finally(function () {
          state.applyingQuality = false;
          renderQualityOptions();
          updateButtons();
          if (reconnect) connectAll();
        });
    }, reconnect ? 350 : 0);
  }

  connectButton.addEventListener('click', connectAll);
  disconnectButton.addEventListener('click', disconnectAll);
  window.addEventListener('beforeunload', disconnectAll);

  document.addEventListener('visibilitychange', function () {
    if (document.hidden && state.connected) {
      streams.forEach(function (stream) { stream.disconnect(); stream.wanted = true; });
    } else if (!document.hidden && state.connected) {
      streams.forEach(function (stream) { stream.connect(); });
    }
  });

  checkHealth();
  loadQuality();
  window.setInterval(checkHealth, 15000);
})();
