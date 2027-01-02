import http from 'k6/http';
import { check, sleep } from 'k6';

// Target base URL (override with: k6 run -e BASE_URL=http://127.0.0.1:8000 simulation/k6-load-test.js)
const BASE_URL = __ENV.BASE_URL || 'http://127.0.0.1:8000';
const TEST_FEN = encodeURIComponent(
  'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
);

export const options = {
  stages: [
    { duration: '15s', target: 10 },
    { duration: '30s', target: 50 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.02'],
    'http_req_duration{endpoint:health}': ['p(95)<50', 'p(99)<120'],
    'http_req_duration{endpoint:engine}': ['p(95)<500', 'p(99)<1000'],
    'http_req_duration{endpoint:nn}': ['p(95)<250', 'p(99)<500'],
  },
};

export default function () {
  // 1. Liveness probe
  const healthRes = http.get(`${BASE_URL}/health`, { tags: { endpoint: 'health' } });
  check(healthRes, { 'health 200': (r) => r.status === 200 });

  // 2. Engine analysis (cached canonical FEN path)
  const engineRes = http.get(`${BASE_URL}/analysis/engine?fen=${TEST_FEN}&depth=8`, {
    tags: { endpoint: 'engine' },
  });
  check(engineRes, { 'engine 200': (r) => r.status === 200 });

  // 3. Experimental NN eval (200 when enabled, 503 when disabled)
  const nnRes = http.get(`${BASE_URL}/analysis/nn?fen=${TEST_FEN}`, {
    tags: { endpoint: 'nn' },
  });
  check(nnRes, { 'nn 200 or 503': (r) => r.status === 200 || r.status === 503 });

  sleep(0.2);
}
