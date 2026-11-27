export default function BackgroundEffects() {
  return (
    <>
      {/* Animated grid */}
      <div className="fixed top-0 left-0 w-full h-full pointer-events-none z-0">
        <div
          className="w-full h-full opacity-30"
          style={{
            background: `
              linear-gradient(90deg, #1e2433 1px, transparent 1px),
              linear-gradient(0deg, #1e2433 1px, transparent 1px)
            `,
            backgroundSize: '50px 50px',
            animation: 'gridMove 20s linear infinite'
          }}
        />
      </div>

      {/* Glow orb 1 */}
      <div
        className="fixed w-[600px] h-[600px] top-[-200px] left-[-200px] pointer-events-none opacity-10"
        style={{
          background: 'radial-gradient(circle, #00d9ff 0%, transparent 70%)',
          filter: 'blur(100px)',
          animation: 'float 8s ease-in-out infinite'
        }}
      />

      {/* Glow orb 2 */}
      <div
        className="fixed w-[600px] h-[600px] bottom-[-200px] right-[-200px] pointer-events-none opacity-10"
        style={{
          background: 'radial-gradient(circle, #00d9ff 0%, transparent 70%)',
          filter: 'blur(100px)',
          animation: 'float 8s ease-in-out infinite',
          animationDelay: '-4s'
        }}
      />
    </>
  );
}