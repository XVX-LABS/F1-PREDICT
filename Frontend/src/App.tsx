import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { HashRouter, Navigate, Route, Routes } from 'react-router-dom';
import Navigation from './components/Navigation';
import Footer from './components/Footer';
import PredictionsPage from './pages/PredictionsPage';
import DriversPage from './pages/DriversPage';
import ReplayPage from './pages/ReplayPage';
import AccuracyPage from './pages/AccuracyPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 60_000, retry: 1, refetchOnWindowFocus: false },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        <div className="app-frame">
          <Navigation />
          <main className="main-content">
            <Routes>
              <Route path="/" element={<PredictionsPage />} />
              <Route path="/drivers" element={<DriversPage />} />
              <Route path="/replay" element={<ReplayPage />} />
              <Route path="/accuracy" element={<AccuracyPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </main>
          <Footer />
        </div>
      </HashRouter>
    </QueryClientProvider>
  );
}
