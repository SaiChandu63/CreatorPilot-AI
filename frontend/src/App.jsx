import { Suspense, lazy, useEffect, useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowRight, ArrowUpRight, BrainCircuit, Clapperboard, Play, Sparkles } from "lucide-react";

const CameraScene = lazy(() => import("./CameraScene.jsx"));

const capabilities = [
  {
    number: "01",
    icon: BrainCircuit,
    title: "A brand that stays in the room.",
    description: "Keep your voice, audience, and point of view close—so every new idea starts with the right context.",
    label: "BRAND MEMORY",
  },
  {
    number: "02",
    icon: Clapperboard,
    title: "From first thought to finished post.",
    description: "Shape campaign ideas and content into work that sounds like you, not another template.",
    label: "CREATOR STUDIO",
  },
  {
    number: "03",
    icon: Sparkles,
    title: "Better work, built on what you learn.",
    description: "Bring past conversations and campaign learnings into the next thing you make.",
    label: "CREATIVE MOMENTUM",
  },
];

const steps = [
  ["01", "Bring your brand", "Give your creative work a clear voice, audience, and direction."],
  ["02", "Make your next move", "Turn the idea in your head into a plan you can put into action."],
  ["03", "Keep what you learn", "Carry useful context forward instead of starting from zero."],
];

function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><span /></span>;
}

function CameraFallback() {
  return (
    <div className="camera-fallback" aria-hidden="true">
      <div className="fallback-camera"><span className="fallback-lens" /></div>
      <span className="fallback-glow" />
    </div>
  );
}

export default function App() {
  const reduceMotion = useReducedMotion();
  const [showCamera, setShowCamera] = useState(false);

  useEffect(() => {
    const lowPower = navigator.deviceMemory && navigator.deviceMemory < 4;
    setShowCamera(!reduceMotion && !lowPower);
  }, [reduceMotion]);

  return (
    <div className="site-shell">
      <header className="site-header">
        <a className="brand-lockup" href="#top" aria-label="CreatorPilot AI home">
          <BrandMark />
          <span className="brand-wordmark">creator<span>pilot</span><sup>AI</sup></span>
        </a>
        <nav className="site-nav" aria-label="Main navigation">
          <a href="#studio">The studio</a>
          <a href="#workflow">How it works</a>
          <a href="#memory">Brand memory</a>
        </nav>
        <a className="header-cta" href="#workflow">Explore CreatorPilot <ArrowUpRight size={15} /></a>
      </header>

      <main id="top">
        <section className="hero-section">
          <div className="hero-grid-pattern" aria-hidden="true" />
          <div className="hero-copy">
            <motion.div
              className="eyebrow"
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55 }}
            >
              <span className="eyebrow-dot" /> YOUR CREATIVE EDGE, ON REPEAT
            </motion.div>
            <motion.h1
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.65, delay: 0.08 }}
            >
              Make work<br />
              that <span>moves</span><br />
              people.
            </motion.h1>
            <motion.p
              className="hero-description"
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: 0.18 }}
            >
              Your creative sidekick for building a brand, finding your next idea, and making work that feels like you.
            </motion.p>
            <motion.div
              className="hero-actions flex flex-wrap items-center gap-3"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.55, delay: 0.28 }}
            >
              <a className="button button-primary" href="#studio">Explore the studio <ArrowRight size={16} /></a>
              <a className="button button-quiet" href="#workflow"><span className="play-icon"><Play size={11} fill="currentColor" /></span> See how it works</a>
            </motion.div>
            <div className="hero-note">
              <span className="note-line" />
              <span>LESS GUESSWORK. MORE GOOD WORK.</span>
            </div>
          </div>

          <motion.div
            className="hero-visual"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.9, delay: 0.15, ease: [0.2, 0.75, 0.25, 1] }}
          >
            <div className="visual-halo visual-halo-one" />
            <div className="visual-halo visual-halo-two" />
            <div className="visual-frame">
              <div className="visual-frame-top">
                <span className="record-indicator" />
                <span>CREATORPILOT STUDIO</span>
                <span className="frame-counter">01 — 03</span>
              </div>
              <div className="camera-stage">
                {showCamera ? (
                  <Suspense fallback={<CameraFallback />}>
                    <CameraScene />
                  </Suspense>
                ) : <CameraFallback />}
              </div>
              <div className="visual-frame-bottom">
                <div>
                  <span className="frame-kicker">MAKE SOMETHING THAT MATTERS</span>
                  <strong>Your next idea starts here.</strong>
                </div>
                <span className="frame-arrow"><ArrowUpRight size={18} /></span>
              </div>
            </div>
            <motion.div
              className="floating-card"
              animate={reduceMotion ? undefined : { y: [0, -8, 0] }}
              transition={{ duration: 5, repeat: Infinity, ease: "easeInOut" }}
            >
              <span className="floating-card-icon"><Sparkles size={15} /></span>
              <span><small>YOUR BRAND, IN CONTEXT</small><strong>Made for your point of view.</strong></span>
            </motion.div>
            <span className="visual-side-note">CREATE WITH INTENTION · 2026</span>
          </motion.div>

          <div className="hero-bottomline">
            <span>CREATORPILOT AI <span className="bottomline-separator">/</span> A CREATIVE WORKSPACE</span>
            <a href="#studio">SCROLL TO EXPLORE <span aria-hidden="true">↓</span></a>
          </div>
        </section>

        <section className="studio-section section-wrap" id="studio">
          <div className="section-heading">
            <div>
              <span className="section-kicker">A THOUGHTFUL TOOLKIT</span>
              <h2>More creating.<br /><span>Less blank page.</span></h2>
            </div>
            <p>Bring your next idea to life with tools shaped around what makes your brand different.</p>
          </div>
          <div className="capability-grid">
            {capabilities.map(({ number, icon: Icon, title, description, label }) => (
              <motion.article
                className="capability-card"
                key={number}
                whileHover={reduceMotion ? undefined : { y: -5 }}
                transition={{ duration: 0.2 }}
              >
                <div className="card-topline"><span>{number}</span><Icon size={20} strokeWidth={1.6} /></div>
                <h3>{title}</h3>
                <p>{description}</p>
                <span className="capability-label">{label}</span>
              </motion.article>
            ))}
          </div>
        </section>

        <section className="workflow-section" id="workflow">
          <div className="section-wrap workflow-inner">
            <div className="workflow-heading">
              <span className="section-kicker">A LITTLE MORE MOMENTUM</span>
              <h2>Your brand.<br />Your next <span>big idea.</span></h2>
              <p>A more thoughtful way to move from what makes you different to what you want to make next.</p>
              <a className="text-link" href="#memory">Meet your creative sidekick <ArrowRight size={15} /></a>
            </div>
            <div className="steps-list">
              {steps.map(([number, title, description]) => (
                <motion.div
                  className="step-row"
                  key={number}
                  initial={{ opacity: 0, x: 14 }}
                  whileInView={{ opacity: 1, x: 0 }}
                  viewport={{ once: true, amount: 0.4 }}
                  transition={{ duration: 0.45 }}
                >
                  <span className="step-number">{number}</span>
                  <div><h3>{title}</h3><p>{description}</p></div>
                  <ArrowUpRight className="step-arrow" size={18} />
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        <section className="memory-section section-wrap" id="memory">
          <div className="memory-art" aria-hidden="true">
            <div className="memory-orbit orbit-outer" />
            <div className="memory-orbit orbit-inner" />
            <div className="memory-center"><BrainCircuit size={27} strokeWidth={1.4} /></div>
            <div className="memory-chip chip-voice"><span>BRAND VOICE</span><strong>Warm, never salesy</strong></div>
            <div className="memory-chip chip-story"><span>WHAT CONNECTS</span><strong>Stories with a point of view</strong></div>
            <span className="memory-pulse pulse-one" />
            <span className="memory-pulse pulse-two" />
          </div>
          <div className="memory-copy">
            <span className="section-kicker">THE MORE YOU USE IT, THE MORE IT KNOWS</span>
            <h2>It remembers<br />what makes you <span>you.</span></h2>
            <p>Your brand details and conversations become useful long-term memory, so each new idea can build on what you have already learned.</p>
            <a className="text-link" href="#top">Back to the beginning <ArrowUpRight size={15} /></a>
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <a className="brand-lockup" href="#top" aria-label="CreatorPilot AI home">
          <BrandMark />
          <span className="brand-wordmark">creator<span>pilot</span><sup>AI</sup></span>
        </a>
        <span className="footer-motto">REMEMBER. LEARN. GROW.</span>
        <span className="footer-copy">© {new Date().getFullYear()} CREATORPILOT AI</span>
      </footer>
    </div>
  );
}
