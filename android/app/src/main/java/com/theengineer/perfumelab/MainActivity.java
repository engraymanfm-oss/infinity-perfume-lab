package com.theengineer.perfumelab;

import android.annotation.SuppressLint;
import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.view.Window;
import android.view.animation.AlphaAnimation;
import android.view.animation.Animation;
import android.view.animation.DecelerateInterpolator;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;

/**
 * Infinity Perfume Lab — واجهة كاملة الشاشة حول مختبر العطور الحيّ.
 * الصفحة تُقدَّم من GitHub Pages وتُحدَّث من المستودع نفسه؛ هذا التطبيق يعرضها فقط،
 * ويفتح روابط الشراء الخارجية (أمازون السعودية، قولدن سنت، سيفورا) في متصفح الجوال،
 * ويعرض لوحة إعادة المحاولة عند انقطاع الاتصال، ويحفظ شاشة إقلاع داكنة فوق الصفحة
 * حتى أول رسم لها فلا يبدو التشغيل كأنه فتح متصفح.
 */
public class MainActivity extends Activity {

    private static final String HOME = "https://engraymanfm-oss.github.io/infinity-perfume-lab/";
    private static final String SITE_HOST = "engraymanfm-oss.github.io";
    private static final String UA_SUFFIX = " PerfumeLabApp/3.1";
    /** رمز طلب إذن المايك من المستخدم (RECORD_AUDIO) قبل تمريره إلى الصفحة. */
    private static final int REQ_MIC = 701;
    /** لون الإقلاع الداكن: خلفية شاشة البداية وشريط الحالة. */
    private static final String SPLASH_COLOR = "#030A18";

    /** روابط البطاقة تُبنى بـ target="_blank"؛ إزالة الخاصية تجعل النقر يصل إلى shouldOverrideUrlLoading. */
    private static final String EXTERNAL_JS =
            "(function(){var fix=function(){try{document.querySelectorAll('a[target=\\\"_blank\\\"]')"
            + ".forEach(function(a){a.removeAttribute('target');});}catch(e){}};fix();"
            + "try{var t=null;new MutationObserver(function(){clearTimeout(t);t=setTimeout(fix,400);})"
            + ".observe(document.documentElement,{childList:true,subtree:true});}catch(e){}})();";

    private WebView web;
    private ProgressBar progress;
    private LinearLayout errorPanel;
    private View splash;
    private boolean firstPageShown = false;
    /** طلب المايك المعلّق من WebView حتى يجيب المستخدم على حوار إذن الأندرويد. */
    private PermissionRequest pendingMicRequest = null;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        Window window = getWindow();
        window.setStatusBarColor(Color.parseColor(SPLASH_COLOR));
        window.setNavigationBarColor(Color.parseColor(SPLASH_COLOR));

        web = findViewById(R.id.web);
        progress = findViewById(R.id.progress);
        errorPanel = findViewById(R.id.errorPanel);
        splash = findViewById(R.id.splash);
        Button retry = findViewById(R.id.retry);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setUserAgentString(s.getUserAgentString() + UA_SUFFIX);

        CookieManager.getInstance().setAcceptCookie(true);
        web.setBackgroundColor(Color.parseColor("#050506"));
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return handleUrl(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleUrl(Uri.parse(url));
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                progress.setVisibility(View.GONE);
                errorPanel.setVisibility(View.GONE);
                hideSplash();
                view.evaluateJavascript(EXTERNAL_JS, null);
            }

            @Override
            public void onPageCommitVisible(WebView view, String url) {
                /* أول رسم فعلي للصفحة: انترو الويب #splash صار على الشاشة، فلا داعي لشاشة الانتظار الأصلية */
                hideSplash();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    hideSplash();
                    showError();
                }
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progress.setProgress(newProgress);
                progress.setVisibility(newProgress >= 100 ? View.GONE : View.VISIBLE);
            }

            /*
             * v3.1: المحادثة المباشرة (getUserMedia / SpeechRecognition) لا تعمل في WebView
             * إلا إذا مُنح طلب الإذن هذا؛ الافتراضي هو الرفض فيظهر «المايك مرفوض من المتصفح».
             * نمنح المايك فقط، وبعد إذن الأندرويد RECORD_AUDIO الفعلي.
             */
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                MainActivity.this.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        if (!askAudioOnly(request)) {
                            denyQuietly(request);
                            return;
                        }
                        if (MainActivity.this.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                                == PackageManager.PERMISSION_GRANTED) {
                            grantAudio(request);
                            return;
                        }
                        // أول استعمال: نُبقي الطلب معلّقًا ونطلب إذن الأندرويد من المستخدم.
                        MainActivity.this.denyOldPending();
                        pendingMicRequest = request;
                        try {
                            MainActivity.this.requestPermissions(
                                    new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC);
                        } catch (Exception e) {
                            pendingMicRequest = null;
                            denyQuietly(request);
                        }
                    }
                });
            }

            @Override
            public void onPermissionRequestCanceled(PermissionRequest request) {
                if (pendingMicRequest == request) {
                    pendingMicRequest = null;
                }
            }
        });

        retry.setOnClickListener(v -> loadHome());
        loadHome();
    }

    private void loadHome() {
        errorPanel.setVisibility(View.GONE);
        progress.setVisibility(View.VISIBLE);
        web.loadUrl(HOME);
    }

    /** هل يطلب الصفحة المايك ضمن موارد الطلب؟ (المصدر الوحيد الذي نمنحه) */
    private static boolean askAudioOnly(PermissionRequest request) {
        String[] res = request == null ? null : request.getResources();
        if (res == null) return false;
        for (String r : res) {
            if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(r)) return true;
        }
        return false;
    }

    private static void grantAudio(PermissionRequest request) {
        try {
            request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
        } catch (Exception ignored) {
            // الطلب انتهى قبل المنح (تنقّل أو إغلاق الصفحة)
        }
    }

    private static void denyQuietly(PermissionRequest request) {
        try {
            request.deny();
        } catch (Exception ignored) {
            // لا شيء
        }
    }

    private void denyOldPending() {
        if (pendingMicRequest != null) {
            denyQuietly(pendingMicRequest);
            pendingMicRequest = null;
        }
    }

    /** نتيجة حوار إذن RECORD_AUDIO: نُكمل الطلب المعلّق أو نرفضه. */
    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQ_MIC) return;
        PermissionRequest req = pendingMicRequest;
        pendingMicRequest = null;
        if (req == null) return;
        boolean granted = grantResults.length > 0
                && grantResults[0] == PackageManager.PERMISSION_GRANTED;
        if (granted) grantAudio(req);
        else denyQuietly(req);
    }

    /** شاشة البداية الأصلية تختفي مرة واحدة فقط، بعد أول رسم للصفحة، بتلاشٍ ناعم. */
    private void hideSplash() {
        if (splash == null || splash.getVisibility() != View.VISIBLE || firstPageShown) {
            return;
        }
        firstPageShown = true;
        AlphaAnimation fade = new AlphaAnimation(1f, 0f);
        fade.setDuration(320);
        fade.setInterpolator(new DecelerateInterpolator());
        fade.setFillAfter(true);
        fade.setAnimationListener(new Animation.AnimationListener() {
            @Override
            public void onAnimationStart(Animation animation) {
            }

            @Override
            public void onAnimationEnd(Animation animation) {
                splash.setVisibility(View.GONE);
            }

            @Override
            public void onAnimationRepeat(Animation animation) {
            }
        });
        splash.startAnimation(fade);
    }

    private void showError() {
        progress.setVisibility(View.GONE);
        errorPanel.setVisibility(View.VISIBLE);
    }

    /** نفس الموقع يبقى داخل التطبيق؛ أي رابط http(s) آخر يُفتح في متصفح الجوال. */
    private boolean handleUrl(Uri uri) {
        if (uri == null) {
            return true;
        }
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase();

        if (("http".equals(scheme) || "https".equals(scheme)) && SITE_HOST.equals(host)) {
            return false;
        }
        if ("http".equals(scheme) || "https".equals(scheme) || "mailto".equals(scheme)
                || "tel".equals(scheme) || "intent".equals(scheme)) {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
            } catch (Exception ignored) {
                // لا تطبيق يستطيع فتح الرابط: نُبقي المستخدم داخل المختبر
            }
        }
        return true;
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && web != null && web.canGoBack()) {
            web.goBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) {
            web.onResume();
        }
    }

    @Override
    protected void onPause() {
        if (web != null) {
            web.onPause();
        }
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        denyOldPending();
        if (web != null) {
            web.destroy();
        }
        super.onDestroy();
    }
}
