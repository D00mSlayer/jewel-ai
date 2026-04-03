'use strict';

const API_BASE = '/api';

angular.module('JewelAI', [])

.service('ApiService', ['$http', function($http) {
  const svc = {};

  svc.getConfig = function() { return $http.get(API_BASE + '/config'); };

  svc.analyzeProduct = function(file) {
    const fd = new FormData();
    fd.append('product_image', file);
    return $http.post(API_BASE + '/analyze-product', fd, {
      headers: { 'Content-Type': undefined },
      transformRequest: angular.identity
    });
  };

  svc.createSession = function(formData) {
    return $http.post(API_BASE + '/sessions', formData, {
      headers: { 'Content-Type': undefined },
      transformRequest: angular.identity
    });
  };

  svc.getSession = function(id) { return $http.get(API_BASE + '/sessions/' + id); };
  svc.generateNarrative = function(id) { return $http.post(API_BASE + '/sessions/' + id + '/generate-narrative'); };

  svc.generateImage = function(sessionId, sceneId) {
    return $http.post(API_BASE + '/sessions/' + sessionId + '/scenes/' + sceneId + '/generate-image');
  };

  svc.regenerateImage = function(sessionId, sceneId) {
    return $http.post(API_BASE + '/sessions/' + sessionId + '/scenes/' + sceneId + '/regenerate');
  };

  svc.imageJobStatus = function(sessionId, jobId) {
    return $http.get(API_BASE + '/sessions/' + sessionId + '/image-job/' + jobId);
  };

  svc.generateVideo = function(id) {
    return $http.post(API_BASE + '/sessions/' + id + '/generate-video');
  };

  svc.videoJobStatus = function(sessionId, jobId) {
    return $http.get(API_BASE + '/sessions/' + sessionId + '/video-job/' + jobId);
  };

  svc.videoUrl = function(sessionId, filename) {
    return filename ? API_BASE + '/sessions/' + sessionId + '/video/' + filename : null;
  };

  svc.updateScene = function(id, sceneId, update) {
    return $http({ method: 'PATCH', url: API_BASE + '/sessions/' + id + '/scenes/' + sceneId, data: update });
  };

  svc.imageUrl = function(sessionId, filename) {
    return filename ? API_BASE + '/sessions/' + sessionId + '/images/' + filename : null;
  };

  return svc;
}])

.controller('PipelineCtrl', ['$scope', '$timeout', '$interval', '$sce', 'ApiService',
function($scope, $timeout, $interval, $sce, ApiService) {

  $scope.theme = localStorage.getItem('jewel-theme') || 'light';
  $scope.toggleTheme = function() {
    $scope.theme = $scope.theme === 'dark' ? 'light' : 'dark';
    localStorage.setItem('jewel-theme', $scope.theme);
  };

  const STEP_ORDER = ['input', 'narrative', 'images', 'complete'];

  $scope.stepDone = function(s) { return STEP_ORDER.indexOf($scope.step) > STEP_ORDER.indexOf(s); };
  $scope.stepActive = function(s) { return $scope.step === s; };

  $scope.step = 'input';
  $scope.session = null;
  $scope.error = null;
  $scope.busy = false;
  $scope.config = { fal_available: false, model_loaded: false, model_description: null };
  $scope.sceneUI = {};

  $scope.form = {
    brief: '', num_scenes: 4, brand_style: '', mood_board: '',
    jewellery_only: false, parse_scenes: false,
    productFile: null, productPreview: null,
    jewelleryAnalysis: null, analysingProduct: false,
    jewelleryEditing: false,
  };

  ApiService.getConfig().then(function(res) {
    $scope.config = res.data;
  });

  $scope.clearError = function() { $scope.error = null; };

  $scope.approvedCount = function() { return $scope.session ? $scope.session.scenes.filter(s => s.approved).length : 0; };
  $scope.imagesGenerated = function() { return $scope.session ? $scope.session.scenes.filter(s => s.image_filename).length : 0; };
  $scope.progressPct = function() {
    if (!$scope.session || !$scope.session.scenes.length) return 0;
    return Math.round($scope.approvedCount() / $scope.session.scenes.length * 100);
  };

  function initSceneUI(scene) {
    if (!$scope.sceneUI[scene.id]) {
      $scope.sceneUI[scene.id] = { loading: false, editing: false, error: null, poller: null };
    }
  }

  function syncSession(serverSession) {
    $scope.session = serverSession;
    $scope.videoBackend = serverSession.video_backend || 'veo';
    $scope.clipMin = $scope.videoBackend === 'veo' ? 4 : 3;
    $scope.clipMax = $scope.videoBackend === 'veo' ? 8 : 15;
    serverSession.scenes.forEach(function(scene) {
      scene.clip_duration = Math.max($scope.clipMin, Math.min($scope.clipMax, scene.clip_duration || $scope.clipMin));
      initSceneUI(scene);
    });
  }

  $scope.onProductFile = function(el) {
    const file = el.files[0];
    if (!file) return;
    $scope.$apply(function() {
      $scope.form.productFile = file;
      $scope.form.jewelleryAnalysis = null;
      $scope.form.analysingProduct = true;
      $scope.form.jewelleryEditing = false;
    });

    const reader = new FileReader();
    reader.onload = e => $scope.$apply(() => { $scope.form.productPreview = e.target.result; });
    reader.readAsDataURL(file);

    ApiService.analyzeProduct(file)
      .then(function(res) {
        $scope.form.jewelleryAnalysis = res.data;
        $scope.form.analysingProduct = false;
      })
      .catch(function() {
        $scope.form.analysingProduct = false;
      });
  };

  $scope.startPipeline = function() {
    if (!$scope.form.brief.trim()) {
      $scope.error = 'Please enter a creative brief.';
      return;
    }
    $scope.error = null;
    $scope.busy = true;

    const fd = new FormData();
    fd.append('brief',           $scope.form.brief);
    fd.append('num_scenes',      $scope.form.num_scenes);
    fd.append('jewellery_only',  $scope.form.jewellery_only  ? 'true' : 'false');
    fd.append('parse_scenes',    $scope.form.parse_scenes    ? 'true' : 'false');
    if ($scope.form.brand_style)  fd.append('brand_style',  $scope.form.brand_style);
    if ($scope.form.mood_board)   fd.append('mood_board',   $scope.form.mood_board);
    if ($scope.form.productFile)  fd.append('product_image', $scope.form.productFile);

    const ja = $scope.form.jewelleryAnalysis;
    if (ja) {
      fd.append('jewellery_type',         ja.type);
      fd.append('jewellery_type_display', ja.display_name);
      fd.append('jewellery_description',  ja.description);
      if (ja.match_spec) fd.append('jewellery_match_spec', ja.match_spec);
    }

    ApiService.createSession(fd)
      .then(res => { $scope.session = res.data; return ApiService.generateNarrative(res.data.session_id); })
      .then(res => { syncSession(res.data); $scope.step = 'narrative'; $scope.busy = false; })
      .catch(err => { $scope.busy = false; $scope.error = (err.data && err.data.detail) || 'Something went wrong. Check your API key.'; });
  };

  $scope.toggleEdit = function(scene) {
    const ui = $scope.sceneUI[scene.id];
    if (ui.editing) ApiService.updateScene($scope.session.session_id, scene.id, { description: scene.description });
    ui.editing = !ui.editing;
  };

  $scope.proceedToImages = function() {
    $scope.step = 'images';
    $scope.generateAllImages();
  };

  $scope.generateAllImages = function() {
    $scope.session.scenes.forEach(function(scene) {
      if (!scene.image_filename) $scope.generateSceneImage(scene);
    });
  };

  function _startImageJobPoller(scene, jobId) {
    var ui = $scope.sceneUI[scene.id];
    if (ui.poller) { $interval.cancel(ui.poller); ui.poller = null; }
    ui.loading = true;

    ui.poller = $interval(function() {
      ApiService.imageJobStatus($scope.session.session_id, jobId)
        .then(function(res) {
          var job = res.data;
          if (job.status === 'complete') {
            $interval.cancel(ui.poller); ui.poller = null;
            scene.image_filename = job.image_filename;
            scene.approved = false;
            ui.loading = false;
          } else if (job.status === 'error') {
            $interval.cancel(ui.poller); ui.poller = null;
            ui.loading = false;
            ui.error = job.message || 'Image generation failed';
          }
        })
        .catch(function() { /* ignore transient poll errors */ });
    }, 3000);
  }

  $scope.generateSceneImage = function(scene) {
    var ui = $scope.sceneUI[scene.id];
    if (ui.loading) return;
    ui.error = null;
    scene.approved = false;

    ApiService.generateImage($scope.session.session_id, scene.id)
      .then(function(res) { _startImageJobPoller(scene, res.data.job_id); })
      .catch(function(err) {
        ui.loading = false;
        ui.error = (err.data && err.data.detail) || 'Failed to queue image generation';
      });
  };

  $scope.regenerateScene = function(scene) {
    var ui = $scope.sceneUI[scene.id];
    if (ui.loading) return;
    ui.error = null;
    scene.approved = false;

    ApiService.regenerateImage($scope.session.session_id, scene.id)
      .then(function(res) { _startImageJobPoller(scene, res.data.job_id); })
      .catch(function(err) {
        ui.loading = false;
        ui.error = (err.data && err.data.detail) || 'Failed to queue regeneration';
      });
  };

  $scope.approveScene = function(scene, approved) {
    scene.approved = approved !== false;
    ApiService.updateScene($scope.session.session_id, scene.id, { approved: scene.approved })
      .then(function() {
        const withImages = $scope.session.scenes.filter(s => s.image_filename);
        if (withImages.length && withImages.every(s => s.approved))
          $timeout(() => { $scope.step = 'complete'; }, 600);
      });
  };

  $scope.imageUrl = function(scene) {
    return $scope.session && scene.image_filename
      ? ApiService.imageUrl($scope.session.session_id, scene.image_filename)
      : null;
  };

  $scope.setClipDuration = function(scene) {
    var clamped = Math.max($scope.clipMin, Math.min($scope.clipMax, parseInt(scene.clip_duration, 10)));
    scene.clip_duration = clamped;
    ApiService.updateScene($scope.session.session_id, scene.id, { clip_duration: clamped });
  };

  $scope.clipMin = 4;
  $scope.clipMax = 8;

  $scope.setVideoBackend = function(backend) {
    if ($scope.videoBackend === backend) return;
    $scope.videoBackend = backend;
    $scope.clipMin = backend === 'veo' ? 4 : 3;
    $scope.clipMax = backend === 'veo' ? 8 : 15;
    var defaultDur = $scope.clipMin;
    $scope.session.scenes.forEach(function(scene) {
      scene.clip_duration = defaultDur;
      ApiService.updateScene($scope.session.session_id, scene.id, { clip_duration: defaultDur });
    });
    $http.patch(API_BASE + '/sessions/' + $scope.session.session_id + '/video-backend', { video_backend: backend });
  };

  $scope.videoSetup = { active: false, loading: false, error: null, done: 0, total: 0, message: '' };
  $scope.videoBackend = 'veo';
  var _videoPoller = null;

  $scope.generateVideo = function() {
    if (_videoPoller) { $interval.cancel(_videoPoller); _videoPoller = null; }
    $scope.videoSetup.active = true;
    $scope.videoSetup.loading = true;
    $scope.videoSetup.error = null;
    $scope.videoSetup.done = 0;
    $scope.videoSetup.total = 0;
    $scope.videoSetup.message = 'Starting…';

    ApiService.generateVideo($scope.session.session_id)
      .then(function(res) {
        var jobId = res.data.job_id;
        $scope.videoSetup.total = res.data.total;
        $scope.videoSetup.message = 'Generating ' + res.data.total + ' clips in parallel…';

        _videoPoller = $interval(function() {
          ApiService.videoJobStatus($scope.session.session_id, jobId)
            .then(function(r) {
              var job = r.data;
              $scope.videoSetup.done = job.done;
              $scope.videoSetup.message = job.message;
              if (job.status === 'complete') {
                $interval.cancel(_videoPoller); _videoPoller = null;
                $scope.videoSetup.loading = false;
                $scope.videoSetup.message = 'Done! ' + job.done + ' clips stitched.';
                _setVideoUrl(job.final_video_filename);
                ApiService.getSession($scope.session.session_id).then(function(r) {
                  syncSession(r.data);
                  $scope.session.final_video_filename = job.final_video_filename;
                });
              } else if (job.status === 'error') {
                $interval.cancel(_videoPoller); _videoPoller = null;
                $scope.videoSetup.loading = false;
                $scope.videoSetup.error = job.message || 'Video generation failed.';
              }
            })
            .catch(function() { });
        }, 2000);
      })
      .catch(function(err) {
        $scope.videoSetup.loading = false;
        $scope.videoSetup.error = (err.data && err.data.detail) || 'Failed to start video generation.';
      });
  };

  $scope.trustedVideoUrl = null;

  function _setVideoUrl(filename) {
    if (!filename || !$scope.session) { $scope.trustedVideoUrl = null; return; }
    var raw = ApiService.videoUrl($scope.session.session_id, filename);
    $scope.trustedVideoUrl = $sce.trustAsResourceUrl(raw);
  }

  $scope.videoUrl = function() {
    return $scope.session && $scope.session.final_video_filename
      ? ApiService.videoUrl($scope.session.session_id, $scope.session.final_video_filename)
      : null;
  };

  $scope.downloadVideo = function() {
    var url = $scope.videoUrl();
    if (!url) return;
    var a = document.createElement('a');
    a.href = url + '?download=true';
    a.download = 'jewel_ai_video.mp4';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  $scope.downloadImage = function(scene) {
    var url = $scope.imageUrl(scene);
    if (!url) return;
    var a = document.createElement('a');
    a.href = url + '?download=true';
    a.download = (scene.id || 'scene') + '.jpg';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  $scope.clipUrl = function(scene) {
    return ($scope.session && scene.clip_filename)
      ? ApiService.videoUrl($scope.session.session_id, scene.clip_filename)
      : null;
  };

  $scope.downloadClip = function(scene) {
    var url = $scope.clipUrl(scene);
    if (!url) return;
    var a = document.createElement('a');
    a.href = url + '?download=true';
    a.download = 'scene_' + (scene.id || 'clip') + '.mp4';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };

  $scope.restart = function() {
    Object.values($scope.sceneUI).forEach(function(ui) {
      if (ui.poller) { $interval.cancel(ui.poller); ui.poller = null; }
    });
    if (_videoPoller) { $interval.cancel(_videoPoller); _videoPoller = null; }
    $scope.videoSetup = { active: false, loading: false, error: null, done: 0, total: 0, message: '' };
    $scope.step = 'input'; $scope.session = null; $scope.sceneUI = {}; $scope.error = null;
    $scope.form = { brief: '', num_scenes: 4, brand_style: '', mood_board: '', jewellery_only: false, parse_scenes: false, productFile: null, productPreview: null, jewelleryAnalysis: null, analysingProduct: false, jewelleryEditing: false };
  };
}]);
