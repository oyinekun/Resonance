import { useState, useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { getPublishedArticles, getCategories } from '@/lib/api';
import { sanitizeText, validateSlug } from '@/lib/security';
import { getSafeArticleSelections, ValidationResult } from '@/lib/articleValidation';
import Header from '../components/Header';
import Footer from '../components/Footer';
import MagazineGrid from '../components/MagazineGrid';
import { NewsTicker } from '../components/NewsTicker';
import { ArticleCardSkeleton, LeadStorySkeleton } from '../components/SkeletonLoaders';

// Types - matching the backend API structure
interface Article {
  id: string;
  title: string;
  slug?: { current: string };
  publishedAt: string;
  mainImage?: { asset?: { _ref: string } };
  excerpt: string;
  isLeadStory?: boolean;
  isFeatured?: boolean;
  isBreakingNews?: boolean;
  readCount?: number;
  mediaType?: 'standard' | 'video';
  author?: {
    name: string;
  };
  categories?: { title: string }[];
  isLatestUpdate?: boolean;
  body?: string;
  excerpt?: string;
  category?: string;
  tags?: string[];
  status?: 'draft' | 'published';
  readingTime?: number;
  wordCount?: number;
}

const Index = () => {
  const [articles, setArticles] = useState<Article[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [lastUpdated, setLastUpdated] = useState<Date>(new Date());
  const [isLiveMode, setIsLiveMode] = useState(false);
  const [validationResult, setValidationResult] = useState<ValidationResult | null>(null);
  const pollingIntervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  console.log('🚀 Index component mounted, loading state:', loading);

  const fetchArticles = async (page = 1) => {
    setLoading(true);
    try {
      const data = await getPublishedArticles({ page, limit: 20 });
      setArticles(data.articles || []);
      setLastUpdated(new Date());
    } catch (error) {
      console.error('Failed to fetch articles:', error);
    } finally {
      setLoading(false);
    }
  };

  const fetchCategories = async () => {
    try {
      const data = await getCategories();
      setCategories(data.categories || []);
    } catch (error) {
      console.error('Failed to fetch categories:', error);
    }
  };

  // Initial fetch
  useEffect(() => {
    fetchArticles();
    fetchCategories();
  }, []);

  // Polling for updates (every 30 seconds)
  useEffect(() => {
    if (isLiveMode) {
      pollingIntervalRef.current = setInterval(() => {
        fetchArticles();
      }, 30000);
    }
    return () => {
      if (pollingIntervalRef.current) {
        clearInterval(pollingIntervalRef.current);
      }
    };
  }, [isLiveMode]);

  // Get lead story (first published article)
  const leadStory = articles.find(a => a.isLeadStory && a.status === 'published') || 
                    articles.find(a => a.status === 'published');

  // Get featured stories (up to 3)
  const featuredStories = articles
    .filter(a => a.isFeatured && a.status === 'published' && a.id !== leadStory?.id)
    .slice(0, 3);

  // Get latest updates (up to 5)
  const latestUpdates = articles
    .filter(a => a.status === 'published' && a.id !== leadStory?.id && !featuredStories.includes(a))
    .slice(0, 5);

  // Get trending (top read count)
  const trending = articles
    .filter(a => a.status === 'published')
    .sort((a, b) => (b.readCount || 0) - (a.readCount || 0))
    .slice(0, 5);

  if (loading) {
    return (
      <div className="min-h-screen bg-gray-900 text-gray-100">
        <Header />
        <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
          <div className="space-y-8">
            <LeadStorySkeleton />
            <ArticleCardSkeleton />
            <ArticleCardSkeleton />
            <ArticleCardSkeleton />
          </div>
        </main>
        <Footer />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-900 text-gray-100">
      <Header />
      
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {/* Header with Live Mode Toggle */}
        <div className="flex items-center justify-between mb-8">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-white">The Resonance</h1>
            <p className="text-gray-400 mt-1">Your trusted source for news, analysis, and stories that matter</p>
          </div>
          <div className="flex items-center gap-4">
            <span className={`flex items-center gap-2 px-3 py-1 rounded-full text-sm ${
              isLiveMode ? 'bg-green-500/20 text-green-400' : 'bg-gray-700 text-gray-300'
            }`}>
              <span className={`w-2 h-2 rounded-full ${isLiveMode ? 'bg-green-400 animate-pulse' : 'bg-gray-500'}`} />
              {isLiveMode ? 'Live' : 'Static'}
            </span>
            <button
              onClick={() => setIsLiveMode(!isLiveMode)}
              className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                isLiveMode 
                  ? 'bg-red-500 hover:bg-red-600 text-white' 
                  : 'bg-gray-800 hover:bg-gray-700 text-white'
              }`}
            >
              {isLiveMode ? 'Pause Live' : 'Go Live'}
            </button>
          </div>
        </div>

        {/* Live indicator */}
        {isLiveMode && (
          <div className="fixed bottom-4 right-4 z-50 bg-green-500/20 border border-green-500/50 text-green-400 px-4 py-2 rounded-lg flex items-center gap-2 animate-pulse">
            <span className="w-2 h-2 bg-green-400 rounded-full" />
            <span className="text-sm font-medium">Live updates enabled</span>
          </div>
        )}

        {/* News Ticker */}
        <NewsTicker topic="breaking news" maxHeadlines={10} />

        {/* Magazine grid: featured + sidebar */}
        <MagazineGrid
          leadStory={leadStory}
          featuredStories={featuredStories}
          latestUpdates={latestUpdates}
          trending={trending}
        />

        </main>
      <Footer />
    </div>
  );
};

export default Index;