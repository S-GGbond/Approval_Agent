import React from "react";
import {
  AbsoluteFill,
  Easing,
  Img,
  interpolate,
  Sequence,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { C, FONT, MONO } from "./theme";
import { HeadLine, PaperBg, Rule, Stamp, Tape, TrafficLights } from "./ui";

const W = 1080;

const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
const ease = Easing.bezier(0.16, 1, 0.3, 1);

/* ---------------- 通用：手绘高亮圈 ---------------- */

const Ring: React.FC<{
  left: number;
  top: number;
  width: number;
  height: number;
  opacity: number;
  scale?: number;
  color?: string;
  radius?: number;
}> = ({ left, top, width, height, opacity, scale = 1, color = C.amber, radius = 20 }) => (
  <div
    style={{
      position: "absolute",
      left,
      top,
      width,
      height,
      border: `4px dashed ${color}`,
      borderRadius: radius,
      boxShadow: `0 0 0 3px ${color}33`,
      opacity,
      scale: String(scale),
    }}
  />
);

/* ---------------- 场景 1：钩子 ---------------- */

const S1: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const rise = (delay: number, dist = 70) => ({
    opacity: interpolate(frame, [delay, delay + 12], [0, 1], clamp),
    translate: `0px ${interpolate(frame, [delay, delay + 18], [dist, 0], {
      ...clamp,
      easing: ease,
    })}px`,
  });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div style={{ position: "absolute", left: 80, right: 80, top: 200 }}>
        <div
          style={{
            scale: String(
              spring({ frame: frame - 2, fps, config: { damping: 200 } })
            ),
            opacity: interpolate(frame, [0, 8], [0, 1], clamp),
          }}
        >
          <Tape>MACC · 本地审批中枢</Tape>
        </div>

        <div style={{ marginTop: 62, ...rise(12) }}>
          <HeadLine size={112}>AI 在跑命令</HeadLine>
        </div>

        <div style={{ marginTop: 8, ...rise(24) }}>
          <HeadLine size={112}>
            你还在
            <span style={{ position: "relative", display: "inline-block" }}>
              <span
                style={{
                  position: "absolute",
                  left: -6,
                  bottom: 6,
                  height: 34,
                  width: interpolate(frame, [36, 56], [0, 224], {
                    ...clamp,
                    easing: ease,
                  }),
                  backgroundColor: C.tape,
                  zIndex: 0,
                }}
              />
              <span style={{ position: "relative", zIndex: 1 }}>闭眼</span>
            </span>
            批？
          </HeadLine>
        </div>
      </div>

      {/* 危险命令卡 */}
      <div
        style={{
          position: "absolute",
          left: 90,
          top: 830,
          width: 900,
          opacity: interpolate(frame, [46, 58], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [46, 66], [120, 0], {
            ...clamp,
            easing: Easing.bezier(0.2, 1.3, 0.4, 1),
          })}px`,
          rotate: "-1.6deg",
        }}
      >
        <div
          style={{
            backgroundColor: C.white,
            border: `3px solid ${C.ink}`,
            borderRadius: 22,
            padding: "30px 34px 34px",
            boxShadow: `10px 12px 0 ${C.ink}1f`,
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
            }}
          >
            <div
              style={{
                fontFamily: MONO,
                fontSize: 26,
                fontWeight: 700,
                letterSpacing: 2,
                color: C.inkSoft,
              }}
            >
              codebuddy · PreToolUse
            </div>
            <div
              style={{
                fontFamily: MONO,
                fontSize: 24,
                fontWeight: 700,
                color: C.red,
                border: `2px solid ${C.red}`,
                borderRadius: 8,
                padding: "4px 12px",
                backgroundColor: C.redSoft,
              }}
            >
              高危写操作
            </div>
          </div>
          <Rule style={{ margin: "22px 0 26px" }} />
          <div
            style={{
              fontFamily: MONO,
              fontSize: 44,
              fontWeight: 700,
              color: C.ink,
              lineHeight: 1.4,
              wordBreak: "break-all",
            }}
          >
            $ git push --force origin main
          </div>
        </div>
      </div>

      {/* 三灯 */}
      <div
        style={{
          position: "absolute",
          left: 90,
          top: 1170,
          display: "flex",
          alignItems: "center",
          gap: 34,
          opacity: interpolate(frame, [78, 92], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [78, 96], [40, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <TrafficLights
          size={64}
          lit={[frame > 84, frame > 92, frame > 100]}
          glow={interpolate(frame, [84, 110], [0, 1], clamp)}
        />
        <div
          style={{
            fontFamily: FONT,
            fontSize: 40,
            fontWeight: 700,
            color: C.inkSoft,
          }}
        >
          黄灯亮起，等你决定
        </div>
      </div>

      {/* 收束 */}
      <div
        style={{
          position: "absolute",
          left: 90,
          right: 90,
          bottom: 230,
          opacity: interpolate(frame, [96, 112], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [96, 114], [36, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <Rule style={{ marginBottom: 28 }} />
        <div
          style={{
            fontFamily: FONT,
            fontSize: 46,
            fontWeight: 900,
            color: C.ink,
          }}
        >
          先拦住，再问你。
        </div>
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 2：多个 Agent 同时等 ---------------- */

const AgentRow: React.FC<{
  name: string;
  tool: string;
  cmd: string;
  delay: number;
  dot: string;
}> = ({ name, tool, cmd, delay, dot }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - delay, fps, config: { damping: 200, mass: 0.8 } });

  return (
    <div
      style={{
        width: 920,
        height: 176,
        backgroundColor: C.white,
        border: `3px solid ${C.ink}`,
        borderRadius: 22,
        padding: "0 34px",
        display: "flex",
        alignItems: "center",
        gap: 26,
        boxShadow: `8px 10px 0 ${C.ink}1a`,
        translate: `${interpolate(s, [0, 1], [-1100, 0])}px 0px`,
        rotate: `${interpolate(s, [0, 1], [-4, -1])}deg`,
      }}
    >
      <div
        style={{
          width: 22,
          height: 22,
          borderRadius: "50%",
          backgroundColor: dot,
          border: `2.5px solid ${C.ink}`,
          flexShrink: 0,
        }}
      />
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "baseline", gap: 16 }}>
          <div
            style={{
              fontFamily: MONO,
              fontSize: 40,
              fontWeight: 700,
              color: C.ink,
            }}
          >
            {name}
          </div>
          <div
            style={{
              fontFamily: MONO,
              fontSize: 24,
              color: C.inkSoft,
              letterSpacing: 1,
            }}
          >
            {tool}
          </div>
        </div>
        <div
          style={{
            marginTop: 10,
            fontFamily: MONO,
            fontSize: 30,
            color: C.inkSoft,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {cmd}
        </div>
      </div>
      <div
        style={{
          fontFamily: FONT,
          fontSize: 26,
          fontWeight: 800,
          color: C.ink,
          backgroundColor: C.tape,
          border: `2.5px solid ${C.ink}`,
          borderRadius: 10,
          padding: "8px 16px",
          flexShrink: 0,
        }}
      >
        待审批
      </div>
    </div>
  );
};

const S2: React.FC = () => {
  const frame = useCurrentFrame();

  const rise = (delay: number) => ({
    opacity: interpolate(frame, [delay, delay + 12], [0, 1], clamp),
    translate: `0px ${interpolate(frame, [delay, delay + 18], [56, 0], {
      ...clamp,
      easing: ease,
    })}px`,
  });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div style={{ position: "absolute", left: 80, right: 80, top: 190 }}>
        <div style={rise(0)}>
          <HeadLine size={96}>
            三个 Agent
            <br />
            同时等你
          </HeadLine>
        </div>
        <div
          style={{
            marginTop: 34,
            display: "flex",
            alignItems: "center",
            gap: 20,
            ...rise(10),
          }}
        >
          <div
            style={{
              fontFamily: FONT,
              fontSize: 44,
              fontWeight: 900,
              color: C.red,
            }}
          >
            3
          </div>
          <div
            style={{
              fontFamily: FONT,
              fontSize: 32,
              fontWeight: 700,
              color: C.inkSoft,
            }}
          >
            个请求排队，全部会阻塞执行
          </div>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          top: 700,
          display: "flex",
          flexDirection: "column",
          gap: 34,
        }}
      >
        <AgentRow
          name="codex"
          tool="Bash"
          cmd="npm test -- --runInBand"
          delay={16}
          dot={C.greenLight}
        />
        <AgentRow
          name="claude"
          tool="Edit"
          cmd="src/app.tsx  +42 −7"
          delay={26}
          dot={C.amber}
        />
        <AgentRow
          name="codebuddy"
          tool="Bash"
          cmd="rm -rf build/ && ./deploy.sh"
          delay={36}
          dot={C.red}
        />
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          bottom: 190,
          fontFamily: FONT,
          fontSize: 34,
          fontWeight: 700,
          color: C.inkSoft,
          opacity: interpolate(frame, [96, 112], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [96, 112], [30, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <Rule style={{ marginBottom: 26 }} />
        一次点错，就是一次事故。
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 3：移动端新界面 ---------------- */

const S3: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const PW = 600;
  const K = PW / 390;
  const PH = 808 * K;

  const enter = spring({ frame: frame - 4, fps, config: { damping: 200, mass: 0.9 } });
  const pop = (d: number) => spring({ frame: frame - d, fps, config: { damping: 12, mass: 0.5 } });
  const ringIn = (d: number) => ({
    opacity: interpolate(frame, [d, d + 9], [0, 1], clamp),
    scale: interpolate(pop(d), [0, 1], [0.72, 1]),
  });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div style={{ position: "absolute", left: 80, right: 80, top: 110 }}>
        <div style={{ opacity: interpolate(frame, [0, 10], [0, 1], clamp) }}>
          <Tape>移动端 · 全新界面</Tape>
        </div>
        <div
          style={{
            marginTop: 40,
            opacity: interpolate(frame, [8, 20], [0, 1], clamp),
            translate: `0px ${interpolate(frame, [8, 26], [46, 0], {
              ...clamp,
              easing: ease,
            })}px`,
          }}
        >
          <HeadLine size={88}>
            手机打开，
            <br />
            一屏看清状态
          </HeadLine>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: (W - PW) / 2,
          top: 470,
          width: PW,
          height: PH,
          translate: `0px ${interpolate(enter, [0, 1], [340, 0])}px`,
          opacity: interpolate(enter, [0, 0.6], [0, 1], clamp),
          border: `3px solid ${C.ink}`,
          borderRadius: 36,
          overflow: "hidden",
          backgroundColor: C.white,
          boxShadow: `0 28px 64px ${C.ink}33, 12px 16px 0 ${C.ink}14`,
        }}
      >
        <Img src={staticFile("mobile-new.png")} style={{ width: "100%", height: "100%" }} />

        {/* 三灯 */}
        <div
          style={{
            position: "absolute",
            left: 105 * K,
            top: 22 * K,
            opacity: ringIn(54).opacity,
            scale: String(ringIn(54).scale),
          }}
        >
          <Ring
            left={0}
            top={0}
            width={92 * K}
            height={34 * K}
            opacity={1}
            color={C.amber}
            radius={24}
          />
        </div>
        {/* 终端入口 */}
        <div
          style={{
            position: "absolute",
            left: 194 * K,
            top: 15 * K,
            opacity: ringIn(72).opacity,
            scale: String(ringIn(72).scale),
          }}
        >
          <Ring
            left={0}
            top={0}
            width={50 * K}
            height={40 * K}
            opacity={1}
            color={C.amber}
            radius={14}
          />
        </div>
        {/* 已连接 */}
        <div
          style={{
            position: "absolute",
            left: 295 * K,
            top: 15 * K,
            opacity: ringIn(90).opacity,
            scale: String(ringIn(90).scale),
          }}
        >
          <Ring
            left={0}
            top={0}
            width={90 * K}
            height={40 * K}
            opacity={1}
            color={C.greenLight}
            radius={24}
          />
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          top: 1760,
          textAlign: "center",
          fontFamily: MONO,
          fontSize: 30,
          fontWeight: 700,
          letterSpacing: 1,
          color: C.inkSoft,
          opacity: interpolate(frame, [104, 118], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [104, 122], [26, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        三灯 · 终端 · 连接状态，一屏全在
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 4：批准 ---------------- */

const PHONE4_W = 760;
const PHONE4_K = PHONE4_W / 390;
const PHONE4_TOP = 560;
const PHONE4_LEFT = (W - PHONE4_W) / 2;

const Phone4: React.FC<{ offset: number; children?: React.ReactNode }> = ({
  offset,
  children,
}) => {
  return (
    <div
      style={{
        position: "absolute",
        left: PHONE4_LEFT,
        top: PHONE4_TOP,
        width: PHONE4_W,
        height: 956 * PHONE4_K,
        translate: `0px ${offset}px`,
        border: `3px solid ${C.ink}`,
        borderRadius: 40,
        overflow: "hidden",
        backgroundColor: C.white,
        boxShadow: `0 26px 60px ${C.ink}33, 12px 16px 0 ${C.ink}14`,
      }}
    >
      <Img
        src={staticFile("sketchbook-mobile.png")}
        style={{ width: "100%", height: "100%" }}
      />
      {children}
    </div>
  );
};

const S4: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const offset = interpolate(frame, [0, 60], [-250, -830], {
    ...clamp,
    easing: Easing.bezier(0.3, 0, 0.4, 1),
  });

  const tap = interpolate(frame, [50, 62, 74], [0, 1, 1], clamp);
  const tapScale = interpolate(frame, [50, 58, 70], [0.6, 1.15, 1], clamp);
  const flash = interpolate(frame, [64, 74, 94], [0, 0.55, 0], clamp);
  const stampIn = spring({ frame: frame - 80, fps, config: { damping: 12, mass: 0.6 } });

  return (
    <AbsoluteFill>
      <PaperBg />
      <Phone4 offset={offset}>
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            bottom: 0,
            height: 260,
            background: `linear-gradient(to top, ${C.green}${Math.round(
              flash * 255
            )
              .toString(16)
              .padStart(2, "0")}, transparent)`,
          }}
        />
      </Phone4>

      {/* 点击指示 */}
      <div
        style={{
          position: "absolute",
          left: 700 - 44,
          top: 1294 - 44,
          width: 88,
          height: 88,
          borderRadius: "50%",
          border: `4px solid ${C.ink}`,
          backgroundColor: `${C.white}44`,
          opacity: tap,
          scale: String(tapScale),
        }}
      />

      {/* 盖章 */}
      <div
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          top: 1010,
          display: "flex",
          justifyContent: "center",
          opacity: interpolate(frame, [80, 88], [0, 1], clamp),
        }}
      >
        <Stamp
          text="已 批 准"
          size={92}
          scale={interpolate(stampIn, [0, 1], [1.9, 1])}
          opacity={interpolate(frame, [80, 88], [0, 1], clamp)}
        />
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          bottom: 150,
          textAlign: "center",
          opacity: interpolate(frame, [96, 112], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [96, 114], [40, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <div
          style={{
            fontFamily: FONT,
            fontSize: 54,
            fontWeight: 900,
            color: C.ink,
          }}
        >
          批准后立即下发
        </div>
        <div
          style={{
            marginTop: 10,
            fontFamily: MONO,
            fontSize: 28,
            color: C.inkSoft,
          }}
        >
          permissionDecision: allow
        </div>
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 5：审批历史 + 检索 ---------------- */

const SHOT5_W = 1010;
const K5 = SHOT5_W / 1902;

const Chip: React.FC<{ children: React.ReactNode; active?: boolean }> = ({
  children,
  active,
}) => (
  <div
    style={{
      fontFamily: MONO,
      fontSize: 26,
      fontWeight: 700,
      color: C.ink,
      backgroundColor: active ? C.tape : C.white,
      border: `2.5px solid ${C.ink}`,
      borderRadius: 12,
      padding: "10px 20px",
      whiteSpace: "nowrap",
    }}
  >
    {children}
  </div>
);

const S5: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pop = (d: number) => spring({ frame: frame - d, fps, config: { damping: 12, mass: 0.5 } });
  const ringIn = (d: number) => ({
    opacity: interpolate(frame, [d, d + 9], [0, 1], clamp),
    scale: interpolate(pop(d), [0, 1], [0.72, 1]),
  });
  const chipIn = (d: number) => ({
    opacity: interpolate(frame, [d, d + 10], [0, 1], clamp),
    translate: `0px ${interpolate(frame, [d, d + 16], [26, 0], {
      ...clamp,
      easing: ease,
    })}px`,
  });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div style={{ position: "absolute", left: 80, right: 80, top: 100 }}>
        <div style={{ opacity: interpolate(frame, [0, 10], [0, 1], clamp) }}>
          <Tape>审批历史 · 全程留痕</Tape>
        </div>
        <div
          style={{
            marginTop: 36,
            opacity: interpolate(frame, [6, 18], [0, 1], clamp),
            translate: `0px ${interpolate(frame, [6, 24], [46, 0], {
              ...clamp,
              easing: ease,
            })}px`,
          }}
        >
          <HeadLine size={84}>
            批过的每一条
            <br />
            都能翻回来
          </HeadLine>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 35,
          top: 580,
          width: SHOT5_W,
          rotate: "-1.2deg",
          opacity: interpolate(frame, [0, 12], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [0, 30], [260, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <div
          style={{
            position: "relative",
            border: `3px solid ${C.ink}`,
            borderRadius: 18,
            overflow: "hidden",
            backgroundColor: C.white,
            boxShadow: `10px 14px 0 ${C.ink}1a, 0 26px 50px ${C.ink}22`,
          }}
        >
          <Img
            src={staticFile("history-safe.png")}
            style={{ width: "100%", display: "block" }}
          />
          {/* 左侧来源筛选 */}
          <div
            style={{
              position: "absolute",
              left: 198 * K5,
              top: 120 * K5,
              opacity: ringIn(78).opacity,
              scale: String(ringIn(78).scale),
            }}
          >
            <Ring
              left={0}
              top={0}
              width={312 * K5}
              height={690 * K5}
              opacity={1}
              color={C.amber}
              radius={16}
            />
          </div>
          {/* 右侧审批详情 */}
          <div
            style={{
              position: "absolute",
              left: 1320 * K5,
              top: 40 * K5,
              opacity: ringIn(132).opacity,
              scale: String(ringIn(132).scale),
            }}
          >
            <Ring
              left={0}
              top={0}
              width={330 * K5}
              height={770 * K5}
              opacity={1}
              color={C.greenLight}
              radius={16}
            />
          </div>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 60,
          right: 60,
          top: 1090,
          display: "flex",
          justifyContent: "center",
          gap: 14,
        }}
      >
        <div style={chipIn(68)}>
          <Chip active>来源项目</Chip>
        </div>
        <div style={chipIn(76)}>
          <Chip active>来源目录</Chip>
        </div>
        <div style={chipIn(84)}>
          <Chip active>助理</Chip>
        </div>
        <div style={chipIn(92)}>
          <Chip>已批准</Chip>
        </div>
        <div style={chipIn(100)}>
          <Chip>已拒绝</Chip>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          top: 1200,
          textAlign: "center",
          fontFamily: FONT,
          fontSize: 32,
          fontWeight: 700,
          color: C.inkSoft,
          opacity: interpolate(frame, [104, 118], [0, 1], clamp),
        }}
      >
        按时间、项目、目录，随时检索
      </div>

      <div
        style={{
          position: "absolute",
          left: 100,
          right: 100,
          top: 1400,
          textAlign: "center",
          opacity: interpolate(frame, [140, 156], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [140, 158], [34, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <Rule style={{ marginBottom: 30 }} />
        <div
          style={{
            fontFamily: FONT,
            fontSize: 60,
            fontWeight: 900,
            color: C.ink,
          }}
        >
          历史，就是证据。
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          top: 1600,
          textAlign: "center",
          fontFamily: MONO,
          fontSize: 28,
          color: C.inkSoft,
          opacity: interpolate(frame, [160, 174], [0, 1], clamp),
        }}
      >
        已批准 · 已拒绝 · 超时拒绝，全部可查
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 6：终端托管 ---------------- */

const SHOT6_W = 980;
const K6 = SHOT6_W / 1280;

const S6: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pop = (d: number) => spring({ frame: frame - d, fps, config: { damping: 12, mass: 0.5 } });
  const ringIn = (d: number) => ({
    opacity: interpolate(frame, [d, d + 9], [0, 1], clamp),
    scale: interpolate(pop(d), [0, 1], [0.72, 1]),
  });
  const chipIn = (d: number) => ({
    opacity: interpolate(frame, [d, d + 10], [0, 1], clamp),
    translate: `0px ${interpolate(frame, [d, d + 16], [26, 0], {
      ...clamp,
      easing: ease,
    })}px`,
  });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div style={{ position: "absolute", left: 80, right: 80, top: 100 }}>
        <div style={{ opacity: interpolate(frame, [0, 10], [0, 1], clamp) }}>
          <Tape>终端托管 · 会话不丢</Tape>
        </div>
        <div
          style={{
            marginTop: 36,
            opacity: interpolate(frame, [6, 18], [0, 1], clamp),
            translate: `0px ${interpolate(frame, [6, 24], [46, 0], {
              ...clamp,
              easing: ease,
            })}px`,
          }}
        >
          <HeadLine size={84}>
            终端也能托管
            <br />
            断了接着跑
          </HeadLine>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 50,
          top: 580,
          width: SHOT6_W,
          rotate: "1deg",
          opacity: interpolate(frame, [0, 12], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [0, 30], [260, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <div
          style={{
            position: "relative",
            border: `3px solid ${C.ink}`,
            borderRadius: 18,
            overflow: "hidden",
            backgroundColor: C.white,
            boxShadow: `10px 14px 0 ${C.ink}1a, 0 26px 50px ${C.ink}22`,
          }}
        >
          <Img
            src={staticFile("terminal-safe.png")}
            style={{ width: "100%", display: "block" }}
          />
          {/* 会话标签 */}
          <div
            style={{
              position: "absolute",
              left: 30 * K6,
              top: 80 * K6,
              opacity: ringIn(56).opacity,
              scale: String(ringIn(56).scale),
            }}
          >
            <Ring
              left={0}
              top={0}
              width={300 * K6}
              height={40 * K6}
              opacity={1}
              color={C.amber}
              radius={12}
            />
          </div>
          {/* 启动 / 结束当前 */}
          <div
            style={{
              position: "absolute",
              left: 988 * K6,
              top: 20 * K6,
              opacity: ringIn(104).opacity,
              scale: String(ringIn(104).scale),
            }}
          >
            <Ring
              left={0}
              top={0}
              width={132 * K6}
              height={42 * K6}
              opacity={1}
              color={C.greenLight}
              radius={12}
            />
          </div>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 60,
          right: 60,
          top: 1320,
          display: "flex",
          justifyContent: "center",
          gap: 16,
        }}
      >
        <div style={chipIn(70)}>
          <Chip active>启动</Chip>
        </div>
        <div style={chipIn(78)}>
          <Chip active>结束当前</Chip>
        </div>
        <div style={chipIn(86)}>
          <Chip>恢复会话</Chip>
        </div>
        <div style={chipIn(94)}>
          <Chip>复制输出</Chip>
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 80,
          right: 80,
          top: 1440,
          textAlign: "center",
          fontFamily: FONT,
          fontSize: 32,
          fontWeight: 700,
          color: C.inkSoft,
          opacity: interpolate(frame, [96, 110], [0, 1], clamp),
        }}
      >
        后台运行 · 会话保留 · 一键接管
      </div>

      <div
        style={{
          position: "absolute",
          left: 100,
          right: 100,
          top: 1580,
          textAlign: "center",
          opacity: interpolate(frame, [130, 146], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [130, 148], [34, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <Rule style={{ marginBottom: 30 }} />
        <div
          style={{
            fontFamily: FONT,
            fontSize: 56,
            fontWeight: 900,
            color: C.ink,
          }}
        >
          关掉窗口，进程还在。
        </div>
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 场景 7：落版 ---------------- */

const S7: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - 4, fps, config: { damping: 200 } });

  return (
    <AbsoluteFill>
      <PaperBg />
      <div
        style={{
          position: "absolute",
          left: 90,
          right: 90,
          top: 620,
          textAlign: "center",
        }}
      >
        <div
          style={{
            fontFamily: FONT,
            fontSize: 200,
            fontWeight: 900,
            letterSpacing: -6,
            color: C.ink,
            lineHeight: 1,
            scale: String(interpolate(s, [0, 1], [0.86, 1])),
            opacity: interpolate(frame, [0, 16], [0, 1], clamp),
          }}
        >
          MACC
        </div>
        <div
          style={{
            marginTop: 26,
            fontFamily: FONT,
            fontSize: 52,
            fontWeight: 800,
            color: C.ink,
            opacity: interpolate(frame, [16, 32], [0, 1], clamp),
            translate: `0px ${interpolate(frame, [16, 34], [30, 0], {
              ...clamp,
              easing: ease,
            })}px`,
          }}
        >
          多 Agent 审批中心
        </div>

        <div
          style={{
            marginTop: 46,
            display: "flex",
            justifyContent: "center",
            opacity: interpolate(frame, [30, 44], [0, 1], clamp),
          }}
        >
          <TrafficLights size={54} lit={[true, true, true]} glow={1.5} />
        </div>

        <div
          style={{
            marginTop: 40,
            display: "flex",
            justifyContent: "center",
            gap: 16,
            opacity: interpolate(frame, [44, 58], [0, 1], clamp),
          }}
        >
          <Chip>审批历史</Chip>
          <Chip>终端托管</Chip>
          <Chip>移动端</Chip>
        </div>

        <div
          style={{
            marginTop: 46,
            fontFamily: MONO,
            fontSize: 30,
            color: "#4A5162",
            letterSpacing: 2,
            opacity: interpolate(frame, [56, 70], [0, 1], clamp),
          }}
        >
          本地运行 · 127.0.0.1 · 令牌鉴权
        </div>
      </div>

      <div
        style={{
          position: "absolute",
          left: 140,
          right: 140,
          top: 1560,
          textAlign: "center",
          opacity: interpolate(frame, [70, 86], [0, 1], clamp),
          translate: `0px ${interpolate(frame, [70, 88], [30, 0], {
            ...clamp,
            easing: ease,
          })}px`,
        }}
      >
        <Rule style={{ marginBottom: 32 }} />
        <div
          style={{
            fontFamily: FONT,
            fontSize: 46,
            fontWeight: 900,
            color: C.ink,
          }}
        >
          让每个命令，都经过你
        </div>
      </div>
    </AbsoluteFill>
  );
};

/* ---------------- 主合成 ---------------- */

export const Promo: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      <Sequence from={0} durationInFrames={150} name="01 钩子">
        <S1 />
      </Sequence>
      <Sequence from={150} durationInFrames={180} name="02 并发">
        <S2 />
      </Sequence>
      <Sequence from={330} durationInFrames={180} name="03 移动端新界面">
        <S3 />
      </Sequence>
      <Sequence from={510} durationInFrames={150} name="04 批准">
        <S4 />
      </Sequence>
      <Sequence from={660} durationInFrames={240} name="05 审批历史">
        <S5 />
      </Sequence>
      <Sequence from={900} durationInFrames={240} name="06 终端托管">
        <S6 />
      </Sequence>
      <Sequence from={1140} durationInFrames={210} name="07 落版">
        <S7 />
      </Sequence>
    </AbsoluteFill>
  );
};
