import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, useParams, useNavigate } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Edit, Trash2, ArrowLeft, Search, Filter } from 'lucide-react';
import toast from 'react-hot-toast';
import { useState } from 'react';
import { api } from '@/lib/api';

interface ContentItem {
  id: string;
  title: string;
  excerpt?: string;
  body?: string;
  category?: string;
  tags?: string[];
  author?: string;
  status?: 'draft' | 'published';
  createdAt?: string;
  updatedAt?: string;
  publishedAt?: string | null;
  sourceHeadlines?: string[];
  sourceUrls?: string[];
  wordCount?: number;
  readingTime?: number;
  collatedGroupId?: string;
  topic?: string;
  keywords?: string[];
  sourcesUsed?: string[];
  model?: string;
  tokensUsed?: number;
  generatedAt?: string;
}

const sectionConfig: { [key: string]: { title: string; type: 'articles' | 'videos' | 'images' } } = {
  lead: { title: 'Lead Story', type: 'articles' },
  featured: { title: 'Featured Stories', type: 'articles' },
  latest: { title: 'Latest Updates', type: 'articles' },
  trending: { title: 'Trending Now', type: 'articles' },
  videos: { title: 'Videos', type: 'videos' },
  images: { title: 'Image Galleries', type: 'images' },
};

// Map section types to status filters
const sectionStatusMap: { [key: string]: 'all' | 'draft' | 'published' } = {
  lead: 'published',
  featured: 'published',
  latest: 'published',
  trending: 'published',
  videos: 'all',
  images: 'all',
};

const fetchContentForSection = async (section: string, search?: string) => {
  const config = sectionConfig[section];
  if (!config) throw new Error('Invalid content section');

  const status = sectionStatusMap[section] || 'all';
  const data = await api.listArticles({ status, limit: 100 });
  
  let articles = data.articles || [];

  // Apply search filter
  if (search) {
    const searchLower = search.toLowerCase();
    articles = articles.filter(a => 
      a.title?.toLowerCase().includes(searchLower) ||
      a.excerpt?.toLowerCase().includes(searchLower) ||
      a.category?.toLowerCase().includes(searchLower) ||
      a.tags?.some(t => t.toLowerCase().includes(searchLower))
    );
  }

  // For specific sections, apply additional filtering
  if (section === 'lead') {
    articles = articles.filter(a => a.is_lead_story === true);
  } else if (section === 'featured') {
    articles = articles.filter(a => a.is_featured === true);
  }

  return articles;
};

const deleteContent = async (id: string) => {
  await api.deleteArticle(id);
};

export default function ContentSection() {
  const { sectionType = '' } = useParams<{ sectionType: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const config = sectionConfig[sectionType] || { title: 'Content', type: 'articles' };
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');

  // Debounce search
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search), 300);
    return () => clearTimeout(timer);
  }, [search]);

  const { data: items, isLoading, error } = useQuery({
    queryKey: ['content-section', sectionType, debouncedSearch],
    queryFn: () => fetchContentForSection(sectionType, debouncedSearch),
    enabled: !!sectionType,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteContent(id),
    onSuccess: () => {
      toast.success('Item deleted successfully!');
      queryClient.invalidateQueries({ queryKey: ['content-section', sectionType, debouncedSearch] });
    },
    onError: (err: Error) => {
      toast.error(`Failed to delete: ${err.message}`);
    },
  });

  const handleDelete = (item: ContentItem) => {
    if (window.confirm(`Are you sure you want to delete "${item.title}"?`)) {
      deleteMutation.mutate(item.id);
    }
  };

  const statusBadge = (status?: string) => {
    switch (status) {
      case 'published':
        return <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-green-500/20 text-green-400">Published</span>;
      case 'draft':
        return <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-gray-500/20 text-gray-400">Draft</span>;
      default:
        return <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-gray-500/20 text-gray-400">—</span>;
    }
  };

  if (isLoading) return <div className="text-center p-8">Loading content...</div>;
  if (error) return <div className="text-center p-8 text-red-500">Error: {error.message}</div>;

  return (
    <div className="space-y-6 p-4 sm:p-6 bg-gray-900 text-gray-200 rounded-lg">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <Button variant="outline" onClick={() => navigate('/admin/dashboard')} className="bg-gray-800 border-gray-700 hover:bg-gray-700">
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Dashboard
        </Button>
        <div className="flex-1 flex items-center gap-4">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500" />
            <Input
              placeholder="Search articles..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-10 bg-gray-800 border-gray-600 text-white placeholder:text-gray-500 focus:border-primary"
            />
          </div>
          <Button asChild variant="default" className="bg-indigo-600 hover:bg-indigo-700">
            <Link to={`/admin/edit/articles/new`}>
              <FileText className="mr-2 h-4 w-4" />
              Create Article
            </Link>
          </Button>
        </div>
      </div>

      <Card className="bg-gray-800/50 border-gray-700/80 shadow-lg">
        <CardHeader>
          <CardTitle className="text-2xl font-bold text-white">Manage {config.title}</CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="space-y-3">
            {items && items.length > 0 ? (
              items.map((item) => (
                <li key={item.id} className="flex flex-col sm:flex-row sm:items-center sm:justify-between p-3 bg-gray-800 rounded-lg border border-gray-700 gap-4">
                  <div className="flex-1 min-w-0">
                    <p className="text-md font-medium text-gray-100 truncate" title={item.title}>{item.title}</p>
                    <div className="flex flex-wrap items-center gap-2 mt-1">
                      {item.category && (
                        <span className="text-xs text-indigo-400 bg-indigo-500/10 px-2 py-0.5 rounded">
                          {item.category}
                        </span>
                      )}
                      {statusBadge(item.status)}
                      {item.tags && item.tags.length > 0 && (
                        <span className="text-xs text-gray-400">
                          {item.tags.slice(0, 3).join(', ')}{item.tags.length > 3 ? '...' : ''}
                        </span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center space-x-2 mt-2 sm:mt-0">
                    {config.type === 'articles' && (
                      <Button asChild variant="outline" size="icon" className="h-9 w-9 bg-gray-700 border-gray-600 hover:bg-gray-600 text-gray-300 hover:text-white">
                        <Link to={`/admin/edit/articles/${item.id}`}><Edit className="h-4 w-4" /></Link>
                      </Button>
                    )}
                    <Button variant="destructive" size="icon" className="h-9 w-9" onClick={() => handleDelete(item)} disabled={deleteMutation.isPending}>
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </li>
              ))
            ) : (
              <div className="text-center py-8">
                <FileText className="mx-auto h-12 w-12 text-gray-500 mb-4" />
                <p className="text-gray-400">No content found in this section.</p>
                <Button asChild variant="default" className="mt-4 bg-indigo-600 hover:bg-indigo-700">
                  <Link to={`/admin/edit/articles/new`}>
                    Create your first article
                  </Link>
                </Button>
              </div>
            )}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}

import { useEffect } from 'react';