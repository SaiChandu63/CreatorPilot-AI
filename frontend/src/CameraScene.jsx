import { Canvas, useFrame } from "@react-three/fiber";
import { Suspense, useRef } from "react";
import * as THREE from "three";

function CameraModel() {
  const rig = useRef();
  const lens = useRef();
  useFrame(({ pointer, clock }) => {
    if (!rig.current || !lens.current) return;
    rig.current.rotation.y += (pointer.x * 0.18 + 0.14 - rig.current.rotation.y) * 0.035;
    rig.current.rotation.x += (-pointer.y * 0.08 - rig.current.rotation.x) * 0.035;
    rig.current.position.y = Math.sin(clock.elapsedTime * 0.65) * 0.055;
    lens.current.rotation.z = Math.sin(clock.elapsedTime * 0.3) * 0.018;
  });

  return (
    <group ref={rig} rotation={[0.02, 0.18, 0]} position={[0, -0.06, 0]}>
      <mesh castShadow receiveShadow position={[0, 0.05, 0]}>
        <boxGeometry args={[2.15, 1.35, 0.78]} />
        <meshStandardMaterial color="#65636a" metalness={0.24} roughness={0.34} />
      </mesh>
      <mesh castShadow position={[0, 0.82, -0.01]}>
        <boxGeometry args={[0.88, 0.28, 0.69]} />
        <meshStandardMaterial color="#36353b" metalness={0.34} roughness={0.32} />
      </mesh>
      <mesh position={[-0.74, 0.1, 0.405]}>
        <boxGeometry args={[0.24, 0.64, 0.035]} />
        <meshStandardMaterial color="#151517" metalness={0.35} roughness={0.4} />
      </mesh>
      <group ref={lens} position={[0.13, 0.04, 0.48]}>
        {[0.61, 0.5, 0.39, 0.28].map((radius, index) => (
          <mesh key={radius} position={[0, 0, index * 0.11]} rotation={[Math.PI / 2, 0, 0]} castShadow>
            <cylinderGeometry args={[radius, radius * 0.96, 0.16, 48]} />
            <meshStandardMaterial
              color={index === 3 ? "#08090b" : index % 2 ? "#111315" : "#28282a"}
              metalness={0.88}
              roughness={index === 3 ? 0.13 : 0.24}
            />
          </mesh>
        ))}
        <mesh position={[0, 0, 0.42]} rotation={[Math.PI / 2, 0, 0]}>
          <cylinderGeometry args={[0.19, 0.19, 0.026, 48]} />
          <meshPhysicalMaterial color="#171e23" metalness={0.8} roughness={0.08} clearcoat={1} />
        </mesh>
        <mesh position={[0.05, 0.055, 0.44]}>
          <circleGeometry args={[0.035, 20]} />
          <meshBasicMaterial color="#f0a2a0" />
        </mesh>
      </group>
      <mesh position={[-0.52, 0.38, 0.405]}>
        <boxGeometry args={[0.28, 0.18, 0.03]} />
        <meshStandardMaterial color="#a82a24" emissive="#47130f" metalness={0.6} roughness={0.3} />
      </mesh>
      <mesh position={[0.82, 0.55, 0.42]}>
        <cylinderGeometry args={[0.16, 0.16, 0.045, 32]} />
        <meshStandardMaterial color="#333336" metalness={0.85} roughness={0.3} />
      </mesh>
    </group>
  );
}

export default function CameraScene() {
  return (
    <div className="camera-canvas" aria-label="Interactive 3D camera model">
      <Canvas
        dpr={[1, 1.4]}
        camera={{ position: [0, 0.2, 4.7], fov: 36 }}
        gl={{ antialias: true, alpha: true, powerPreference: "low-power" }}
        shadows
      >
        <Suspense fallback={null}>
          <ambientLight intensity={2} />
          <directionalLight position={[3, 5, 4]} intensity={5} castShadow />
          <pointLight position={[-3, 0, 1]} color="#e23b30" intensity={46} distance={8} />
          <pointLight position={[2, -2, -1]} color="#8f2924" intensity={18} distance={7} />
          <pointLight position={[0, 3, 4]} color="#f0e2db" intensity={60} distance={10} />
          <CameraModel />
          <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -1.05, 0]} receiveShadow>
            <planeGeometry args={[8, 5]} />
            <shadowMaterial transparent opacity={0.28} />
          </mesh>
        </Suspense>
      </Canvas>
    </div>
  );
}
