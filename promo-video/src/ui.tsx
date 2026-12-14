import React from "react";
import { AbsoluteFill } from "remotion";
import { C, FONT, MONO } from "./theme";

export const PaperBg: React.FC<{ dots?: boolean }> = ({ dots = true }) => {
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {dots ? (
        <AbsoluteFill
          style={{
            backgroundImage: `radial-gradient(${C.ink}1a 1.6px, transparent 1.6px)`,
            backgroundSize: "30px 30px",
            opacity: 0.55,
          }}
        />
      ) : null}
      <AbsoluteFill
        style={{
          background: `radial-gradient(115% 75% at 50% 30%, ${C.white} 0%, ${C.paper} 52%, ${C.paperDeep} 100%)`,
          opacity: 0.9,
        }}
      />
      {/* 纸面内框：模拟手账本的粗描边 */}
      <div
        style={{
          position: "absolute",
          inset: 22,
          border: `3px solid ${C.ink}`,
          borderRadius: 30,
          opacity: 0.9,
        }}
      />
    </AbsoluteFill>
  );
};

export const Tape: React.FC<{
  children: React.ReactNode;
  rotate?: number;
  fontSize?: number;
  style?: React.CSSProperties;
}> = ({ children, rotate = -1.6, fontSize = 30, style }) => {
  return (
    <div
      style={{
        alignSelf: "flex-start",
        backgroundColor: C.tape,
        border: `2.5px solid ${C.ink}`,
        borderRadius: 10,
        padding: `${fontSize * 0.32}px ${fontSize * 0.72}px`,
        fontFamily: MONO,
        fontSize,
        fontWeight: 700,
        letterSpacing: 1,
        color: C.ink,
        rotate: `${rotate}deg`,
        boxShadow: `4px 4px 0 ${C.ink}22`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export const TrafficLights: React.FC<{
  size?: number;
  lit?: [boolean, boolean, boolean];
  glow?: number;
}> = ({ size = 58, lit = [true, true, true], glow = 1 }) => {
  const colors = [C.gray, C.amber, C.greenLight];
  return (
    <div style={{ display: "flex", gap: size * 0.28, alignItems: "center" }}>
      {colors.map((color, i) => {
        const on = lit[i];
        return (
          <div
            key={i}
            style={{
              width: size,
              height: size,
              borderRadius: "50%",
              backgroundColor: on ? color : C.gray,
              border: `2.5px solid ${C.ink}`,
              boxShadow: on
                ? `0 0 ${size * 0.55 * glow}px ${color}aa, 0 0 0 ${
                    size * 0.1
                  }px ${color}33`
                : "none",
              opacity: on ? 1 : 0.45,
            }}
          />
        );
      })}
    </div>
  );
};

export const Stamp: React.FC<{
  text: string;
  color?: string;
  size?: number;
  scale?: number;
  opacity?: number;
  rotate?: number;
}> = ({ text, color = C.green, size = 84, scale = 1, opacity = 1, rotate = -11 }) => {
  return (
    <div
      style={{
        border: `${size * 0.075}px solid ${color}`,
        borderRadius: size * 0.18,
        padding: `${size * 0.12}px ${size * 0.3}px`,
        color,
        fontFamily: FONT,
        fontWeight: 900,
        fontSize: size,
        letterSpacing: size * 0.08,
        rotate: `${rotate}deg`,
        scale: String(scale),
        opacity,
        boxShadow: `inset 0 0 0 ${size * 0.03}px ${color}55`,
      }}
    >
      {text}
    </div>
  );
};

export const HeadLine: React.FC<{
  children: React.ReactNode;
  size?: number;
  color?: string;
  style?: React.CSSProperties;
}> = ({ children, size = 92, color = C.ink, style }) => {
  return (
    <div
      style={{
        fontFamily: FONT,
        fontSize: size,
        fontWeight: 900,
        lineHeight: 1.12,
        letterSpacing: -1,
        color,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export const Rule: React.FC<{ width?: number | string; style?: React.CSSProperties }> = ({
  width = "100%",
  style,
}) => (
  <div
    style={{
      width,
      borderTop: `2px dashed ${C.rule}`,
      ...style,
    }}
  />
);
