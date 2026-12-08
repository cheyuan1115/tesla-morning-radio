import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import storyboard from './storyboard_v3.json';

// v3 Clean High-Contrast Flat-Editorial Template for 早安咖啡聊世界
// - Zero talking heads, zero crude hand-drawn SVGs, zero expensive CSS blur
// - Mobile-first extra-large fonts (min body >= 34px, subtitles 52-60px)
// - High-frequency beats switching every ~12-18s (~120+ beats per 30-min episode)

const BG_THEMES = {
  navy: '#0b1120',
  slate: '#0f172a',
  plum: '#170f21',
  teal: '#091a1f',
  crimson: '#1a0e14',
  amber: '#17130a',
};

export const EpisodeVideoV3 = () => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const now = frame / fps;

  const { beats, captions, dateLabel, audioFile, brandName = '早安咖啡聊世界' } = storyboard;

  // Binary / linear lookup for current beat
  let beat = beats[beats.length - 1];
  for (let i = 0; i < beats.length; i++) {
    if (now >= beats[i].start && now < beats[i].end) {
      beat = beats[i];
      break;
    }
  }

  let cap = captions[captions.length - 1];
  for (let i = 0; i < captions.length; i++) {
    if (now >= captions[i].start && now < captions[i].end) {
      cap = captions[i];
      break;
    }
  }

  const lf = Math.max(0, Math.round((now - beat.start) * fps));
  const beatDur = Math.max(1, beat.end - beat.start);
  const beatProg = Math.min(1, Math.max(0, (now - beat.start) / beatDur));

  const pop = spring({ frame: lf, fps, config: { damping: 13, stiffness: 175 } });
  const slideY = interpolate(pop, [0, 1], [32, 0]);
  const fade = interpolate(lf, [0, 5], [0, 1], { extrapolateRight: 'clamp' });
  const imgScale = interpolate(beatProg, [0, 1], [1.0, 1.09]);
  const imgPanX = interpolate(beatProg, [0, 1], [-18, 18]);

  // Animate numeric stat value count-up over first 1.2s
  const formatAnimatedStat = (raw) => {
    if (!raw) return '';
    const m = String(raw).match(/^([+-]?)(\d[\d,]*(?:\.\d+)?)(.*)$/);
    if (!m) return raw;
    const [, sign, numStr, suffix] = m;
    const hasComma = numStr.includes(',');
    const decMatch = numStr.match(/\.(\d+)/);
    const decPlaces = decMatch ? decMatch[1].length : 0;
    const target = parseFloat(numStr.replace(/,/g, ''));
    const p = interpolate(lf, [0, Math.round(fps * 1.15)], [0, 1], { extrapolateRight: 'clamp' });
    const eased = 1 - Math.pow(1 - p, 3);
    const val = target * eased;
    let formatted = decPlaces > 0 ? val.toFixed(decPlaces) : String(Math.round(val));
    if (hasComma) {
      const parts = formatted.split('.');
      parts[0] = Number(parts[0]).toLocaleString('en-US');
      formatted = parts.join('.');
    }
    return `${sign}${formatted}${suffix}`;
  };

  // Staggered bullet reveal helper
  const bulletAnim = (idx, total) => {
    const startFrac = total <= 1 ? 0 : idx * (0.55 / Math.max(1, total - 1));
    const startFrame = Math.round(startFrac * beatDur * fps);
    const age = lf - startFrame;
    const sp = spring({ frame: Math.max(0, age), fps, config: { damping: 14, stiffness: 165 } });
    const visible = age >= 0;
    const isActive = age >= 0 && (idx === total - 1 || lf < Math.round((idx + 1) * (0.55 / Math.max(1, total - 1)) * beatDur * fps));
    return {
      opacity: visible ? interpolate(age, [0, 5], [0, 1], { extrapolateRight: 'clamp' }) : 0,
      transform: `translateX(${visible ? interpolate(sp, [0, 1], [36, 0]) : 36}px)`,
      isActive,
    };
  };

  const accent = beat.accent || '#38bdf8';
  const bg = BG_THEMES[beat.theme] || '#0f172a';
  const speakerColor = cap.speaker === 'Peggy' ? '#f472b6' : '#38bdf8';

  const capLen = cap.text.length;
  const subFontSize = capLen <= 15 ? 64 : capLen <= 20 ? 58 : 52;

  const totalProg = Math.min(1, frame / Math.max(1, durationInFrames));

  return (
    <AbsoluteFill
      style={{
        backgroundColor: bg,
        fontFamily: '"PingFang TC", "Noto Sans TC", -apple-system, sans-serif',
        color: '#ffffff',
        overflow: 'hidden',
      }}
    >
      <Audio src={staticFile(audioFile)} />

      {/* Subtle drifting flat geometric accents (zero blur = 3x faster render) */}
      <svg viewBox="0 0 1920 1080" style={{ position: 'absolute', inset: 0, opacity: 0.14 }}>
        <circle cx={1760 + Math.sin(now * 0.55) * 42} cy={140 + Math.cos(now * 0.4) * 28} r="240" fill={accent} />
        <circle cx={140 + Math.cos(now * 0.45) * 38} cy={860 + Math.sin(now * 0.5) * 30} r="190" fill={accent} />
        <circle cx={960 + Math.sin(now * 0.35) * 90} cy={520 + Math.cos(now * 0.3) * 45} r="110" fill={accent} opacity="0.35" />
        <line x1="0" y1="106" x2="1920" y2="106" stroke="#334155" strokeWidth="2" />
        <line x1="0" y1="106" x2={1920 * beatProg} y2="106" stroke={accent} strokeWidth="4" />
      </svg>

      {/* Top HUD */}
      <div
        style={{
          position: 'absolute',
          top: 28,
          left: 52,
          right: 52,
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <div
            style={{
              background: '#ef4444',
              border: '3px solid #020617',
              padding: '6px 18px',
              borderRadius: 10,
              fontSize: 32,
              fontWeight: 900,
              letterSpacing: 1,
            }}
          >
            ON AIR
          </div>
          <div style={{ fontSize: 36, fontWeight: 900, color: '#f8fafc' }}>
            {brandName}  •  {dateLabel}
          </div>
        </div>
        <div
          style={{
            background: '#1e293b',
            border: `3px solid ${accent}`,
            padding: '7px 26px',
            borderRadius: 999,
            fontSize: 34,
            fontWeight: 900,
            color: '#f8fafc',
          }}
        >
          {beat.chapter || '國際財經早報'}
        </div>
      </div>

      {/* Main Content Stage */}
      <div
        style={{
          position: 'absolute',
          top: 122,
          left: 56,
          right: 56,
          bottom: 224,
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          opacity: fade,
        }}
      >
        {/* 1. CHAPTER TITLE CARD */}
        {beat.type === 'chapter_title' && (
          <div
            style={{
              position: 'relative',
              width: '100%',
              height: '100%',
              borderRadius: 34,
              overflow: 'hidden',
              border: `5px solid ${accent}`,
              background: '#0f172a',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            {beat.image && (
              <Img
                src={staticFile(beat.image)}
                style={{
                  position: 'absolute',
                  inset: 0,
                  width: '100%',
                  height: '100%',
                  objectFit: 'cover',
                  opacity: 0.32,
                  transform: `scale(${imgScale})`,
                }}
              />
            )}
            <div style={{ position: 'relative', textAlign: 'center', padding: '0 80px', transform: `translateY(${slideY}px)` }}>
              <div
                style={{
                  display: 'inline-block',
                  background: accent,
                  color: '#020617',
                  fontWeight: 900,
                  fontSize: 38,
                  padding: '10px 32px',
                  borderRadius: 14,
                  marginBottom: 24,
                }}
              >
                {beat.badge || beat.chapter}
              </div>
              <div style={{ fontSize: 82, fontWeight: 900, lineHeight: 1.18, color: '#ffffff' }}>
                {beat.headline}
              </div>
              {beat.sub && (
                <div style={{ fontSize: 44, fontWeight: 700, color: '#e2e8f0', marginTop: 22, lineHeight: 1.38 }}>
                  {beat.sub}
                </div>
              )}
            </div>
          </div>
        )}

        {/* 2. PHOTO + KEY POINTS CARD */}
        {beat.type === 'photo_card' && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1.05fr 1fr',
              gap: 38,
              width: '100%',
              height: '100%',
              alignItems: 'stretch',
            }}
          >
            <div
              style={{
                borderRadius: 30,
                overflow: 'hidden',
                border: `5px solid ${accent}`,
                background: '#020617',
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              <div style={{ flex: 1, overflow: 'hidden', position: 'relative' }}>
                <Img
                  src={staticFile(beat.image || 'wallstreet.jpg')}
                  style={{
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    transform: `scale(${imgScale}) translateX(${imgPanX}px)`,
                  }}
                />
              </div>
              <div
                style={{
                  padding: '16px 26px',
                  background: '#0f172a',
                  borderTop: `3px solid ${accent}66`,
                  fontSize: 36,
                  fontWeight: 800,
                  color: '#e2e8f0',
                }}
              >
                📍 {beat.photoCaption || beat.chapter}
              </div>
            </div>

            <div
              style={{
                background: '#1e293b',
                border: '4px solid #334155',
                borderRadius: 30,
                padding: '38px 42px',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                gap: 24,
                transform: `translateY(${slideY}px)`,
              }}
            >
              <div
                style={{
                  display: 'inline-block',
                  alignSelf: 'flex-start',
                  background: `${accent}2b`,
                  border: `2px solid ${accent}`,
                  color: accent,
                  fontSize: 36,
                  fontWeight: 900,
                  padding: '6px 22px',
                  borderRadius: 12,
                }}
              >
                {beat.badge || '重點解析'}
              </div>
              <div style={{ fontSize: 56, fontWeight: 900, lineHeight: 1.2, color: '#ffffff' }}>
                {beat.headline}
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                {(beat.points || []).map((pt, i, arr) => {
                  const ba = bulletAnim(i, arr.length);
                  return (
                    <div
                      key={i}
                      style={{
                        display: 'flex',
                        gap: 16,
                        fontSize: 42,
                        fontWeight: 700,
                        color: '#f1f5f9',
                        lineHeight: 1.38,
                        background: ba.isActive ? '#172554' : '#0f172a',
                        borderLeft: `8px solid ${accent}`,
                        padding: '16px 22px',
                        borderRadius: 14,
                        opacity: ba.opacity,
                        transform: ba.transform,
                      }}
                    >
                      <span>{pt}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* 3. BIG STAT POP CARD */}
        {beat.type === 'stat_pop' && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1fr 1.15fr',
              gap: 40,
              width: '100%',
              height: '100%',
              alignItems: 'center',
            }}
          >
            <div
              style={{
                background: '#1e293b',
                border: `6px solid ${accent}`,
                borderRadius: 34,
                padding: '48px 46px',
                height: '88%',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                transform: `scale(${pop})`,
              }}
            >
              <div style={{ fontSize: 40, fontWeight: 900, color: accent }}>
                {beat.statLabel || '關鍵數字'}
              </div>
              <div
                style={{
                  fontSize: (beat.statValue || '').length > 6 ? 108 : 142,
                  fontWeight: 900,
                  color: '#ffffff',
                  lineHeight: 1.08,
                  margin: '20px 0',
                }}
              >
                {formatAnimatedStat(beat.statValue)}
              </div>
              <div style={{ fontSize: 42, fontWeight: 700, color: '#cbd5e1', lineHeight: 1.38 }}>
                {beat.statSub}
              </div>
            </div>

            <div
              style={{
                background: '#0f172a',
                border: '4px solid #334155',
                borderRadius: 34,
                padding: '44px 48px',
                height: '88%',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                gap: 24,
                transform: `translateY(${slideY}px)`,
              }}
            >
              <div style={{ fontSize: 56, fontWeight: 900, lineHeight: 1.22, color: '#ffffff' }}>
                {beat.headline}
              </div>
              {(beat.points || []).map((pt, i) => (
                <div
                  key={i}
                  style={{
                    fontSize: 42,
                    fontWeight: 700,
                    color: '#e2e8f0',
                    lineHeight: 1.42,
                    display: 'flex',
                    gap: 14,
                  }}
                >
                  <span style={{ color: accent, fontWeight: 900 }}>▸</span>
                  <span>{pt}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* 4. SPLIT VS / COMPARISON CARD */}
        {beat.type === 'vs_split' && (
          <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <div style={{ fontSize: 60, fontWeight: 900, marginBottom: 28, textAlign: 'center', color: '#ffffff' }}>
              {beat.headline}
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 38, flex: 1, maxHeight: 560 }}>
              <div
                style={{
                  background: '#1e293b',
                  border: `6px solid ${beat.leftColor || '#38bdf8'}`,
                  borderRadius: 32,
                  padding: '38px 42px',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'center',
                  gap: 20,
                  transform: `translateY(${slideY}px)`,
                }}
              >
                <div style={{ fontSize: 50, fontWeight: 900, color: beat.leftColor || '#38bdf8' }}>
                  {beat.leftTitle}
                </div>
                {(beat.leftPoints || []).map((pt, i) => (
                  <div key={i} style={{ fontSize: 42, fontWeight: 700, color: '#f8fafc', lineHeight: 1.4 }}>
                    • {pt}
                  </div>
                ))}
              </div>

              <div
                style={{
                  background: '#1e293b',
                  border: `6px solid ${beat.rightColor || '#fb7185'}`,
                  borderRadius: 32,
                  padding: '38px 42px',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'center',
                  gap: 20,
                  transform: `translateY(${slideY * 1.4}px)`,
                }}
              >
                <div style={{ fontSize: 50, fontWeight: 900, color: beat.rightColor || '#fb7185' }}>
                  {beat.rightTitle}
                </div>
                {(beat.rightPoints || []).map((pt, i) => (
                  <div key={i} style={{ fontSize: 42, fontWeight: 700, color: '#f8fafc', lineHeight: 1.4 }}>
                    • {pt}
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* 5. TAKEAWAY / STRUCTURED SUMMARY CARD (replaces 本段金句) */}
        {beat.type === 'takeaway_card' && (
          <div
            style={{
              width: '94%',
              background: '#1e293b',
              border: `6px solid ${accent}`,
              borderRadius: 36,
              padding: '44px 56px',
              display: 'flex',
              flexDirection: 'column',
              justifyContent: 'center',
              gap: 24,
              transform: `translateY(${slideY}px)`,
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
              <div
                style={{
                  background: accent,
                  color: '#020617',
                  fontSize: 36,
                  fontWeight: 900,
                  padding: '8px 24px',
                  borderRadius: 12,
                }}
              >
                {beat.badge || beat.chapter}
              </div>
              <div style={{ fontSize: 56, fontWeight: 900, color: '#ffffff', lineHeight: 1.2 }}>
                {beat.headline}
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
              {(beat.points || []).map((pt, i, arr) => {
                const ba = bulletAnim(i, arr.length);
                return (
                  <div
                    key={i}
                    style={{
                      background: ba.isActive ? '#172554' : '#0f172a',
                      borderLeft: `8px solid ${accent}`,
                      borderRadius: 16,
                      padding: '18px 26px',
                      fontSize: 44,
                      fontWeight: 800,
                      color: '#f8fafc',
                      lineHeight: 1.38,
                      opacity: ba.opacity,
                      transform: ba.transform,
                    }}
                  >
                    {pt}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* 6. TREND CHART CARD (Pure data viz — zero crude cars) */}
        {beat.type === 'trend_chart' && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: '1.15fr 1fr',
              gap: 38,
              width: '100%',
              height: '100%',
              alignItems: 'center',
            }}
          >
            <div
              style={{
                background: '#1e293b',
                border: `5px solid ${accent}`,
                borderRadius: 32,
                padding: '36px 40px',
                height: '88%',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'space-between',
              }}
            >
              <div style={{ fontSize: 44, fontWeight: 900, color: accent }}>
                {beat.chartTitle || beat.headline}
              </div>
              <svg viewBox="0 0 640 310" style={{ width: '100%', height: 320 }}>
                <line x1="20" y1="60" x2="620" y2="60" stroke="#334155" strokeWidth="3" strokeDasharray="10 10" />
                <line x1="20" y1="155" x2="620" y2="155" stroke="#334155" strokeWidth="3" strokeDasharray="10 10" />
                <line x1="20" y1="250" x2="620" y2="250" stroke="#334155" strokeWidth="3" strokeDasharray="10 10" />
                <path
                  d={
                    beat.direction === 'up'
                      ? 'M30 255 L140 225 L235 235 L335 155 L435 130 L520 75 L600 45'
                      : 'M30 55 L140 78 L230 68 L320 142 L415 128 L510 218 L600 268'
                  }
                  fill="none"
                  stroke={accent}
                  strokeWidth="15"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeDasharray="950"
                  strokeDashoffset={interpolate(lf, [0, 28], [950, 0], { extrapolateRight: 'clamp' })}
                />
                <circle
                  cx="600"
                  cy={beat.direction === 'up' ? 45 : 268}
                  r={interpolate(lf, [22, 32], [0, 16], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}
                  fill="#fde047"
                  stroke="#020617"
                  strokeWidth="4"
                />
              </svg>
              <div style={{ fontSize: 40, fontWeight: 800, color: '#e2e8f0' }}>
                {beat.chartFooter}
              </div>
            </div>

            <div
              style={{
                background: '#0f172a',
                border: '4px solid #334155',
                borderRadius: 32,
                padding: '40px 44px',
                height: '88%',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                gap: 22,
                transform: `translateY(${slideY}px)`,
              }}
            >
              <div style={{ fontSize: 54, fontWeight: 900, lineHeight: 1.24, color: '#ffffff' }}>
                {beat.headline}
              </div>
              {(beat.points || []).map((pt, i) => (
                <div key={i} style={{ fontSize: 42, fontWeight: 700, color: '#e2e8f0', lineHeight: 1.4 }}>
                  ▸ {pt}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Extra-Large Mobile-First Subtitle Bar */}
      <div
        style={{
          position: 'absolute',
          left: 52,
          right: 52,
          bottom: 30,
          background: '#020617',
          border: `5px solid ${speakerColor}`,
          borderRadius: 26,
          padding: '20px 34px',
          display: 'flex',
          alignItems: 'center',
          gap: 24,
        }}
      >
        <div
          style={{
            background: speakerColor,
            color: '#020617',
            fontWeight: 900,
            fontSize: 38,
            padding: '10px 26px',
            borderRadius: 14,
            flexShrink: 0,
          }}
        >
          {cap.speaker}
        </div>
        {/* Living audio equalizer bars */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 5, height: 44, flexShrink: 0 }}>
          {[0, 1, 2, 3, 4].map((b) => {
            const h = 10 + Math.abs(Math.sin(now * 9.5 + b * 1.4)) * 32;
            return (
              <div
                key={b}
                style={{
                  width: 7,
                  height: h,
                  borderRadius: 99,
                  background: speakerColor,
                }}
              />
            );
          })}
        </div>
        <div style={{ fontSize: subFontSize, fontWeight: 900, lineHeight: 1.24, color: '#ffffff' }}>
          {cap.text}
        </div>
      </div>

      {/* Bottom Episode Progress Line */}
      <div
        style={{
          position: 'absolute',
          left: 0,
          right: 0,
          bottom: 0,
          height: 8,
          background: '#1e293b',
        }}
      >
        <div
          style={{
            width: `${(totalProg * 100).toFixed(2)}%`,
            height: '100%',
            background: accent,
          }}
        />
      </div>
    </AbsoluteFill>
  );
};
