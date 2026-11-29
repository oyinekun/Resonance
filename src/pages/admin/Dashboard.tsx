import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Newspaper, Star, Zap, Edit, Trash2, PlusCircle, Loader2 } from 'lucide-react';
import toast from 'react-hot-toast';
import { api } from '@/lib/api';

// Types
interface Article {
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

interface AdminStats {
  articles: {
    drafts: number;
    published: number;
    total: number;
  };
  users: {
    total: number;
    admins: number;
    editors: number;
  };
  system: {
    uptime: string;
    version: string;
  };
}

// Fetcher - Uses Flask backend
const fetchAdminStats = async (): Promise<AdminStats> => {
  return api.getAdminStats();
};

const fetchArticlesForDashboard = async (): Promise<Article[]> => {
  const data = await api.listArticles({ status: 'all', limit: 50 });
  return data.articles || [];
};

const deleteArticle = async (id: string): Promise<void> => {
  await api.deleteArticle(id);
};

// Article List Component
const ArticleListSection = ({ 
  title, 
  icon, 
  filterStatus 
}: { 
  title: string; 
  icon: React.ReactNode; 
  filterStatus: 'all' | 'draft' | 'published';
}) => {
  const queryClient = useQueryClient();

  const { data: articles, isLoading, error } = useQuery({
    queryKey: ['dashboard-articles', filterStatus],
    queryFn: () => fetchArticlesForDashboard(),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => deleteArticle(id),
    onSuccess: () => {
      toast.success('Article deleted!');
      queryClient.invalidateQueries({ queryKey: ['dashboard-articles', filterStatus] });
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] });
    },
    onError: (err: Error) => toast.error(`Deletion failed: ${err.message}`),
  });

  // Filter articles by status
  const filteredArticles = articles?.filter(a => 
    filterStatus === 'all' || a.status === filterStatus
  ) || [];

  return (
    <Card className="bg-gray-800/50 border-gray-700/80 shadow-lg">
      <CardHeader className="flex flex-row items-center justify-between">
        <div className="flex items-center gap-3 text-gray-200">
          {icon}
          <CardTitle className="text-lg font-semibold">{title}</CardTitle>
        </div>
      </CardHeader>
      <CardContent>
        {isLoading ? (
          <div className="flex justify-center items-center h-24"><Loader2 className="animate-spin"/></div>
        ) : error ? (
          <p className="text-red-400">Failed to load articles.</p>
        ) : filteredArticles.length > 0 ? (
          <ul className="space-y-3">
            {filteredArticles.map((article) => (
              <li key={article.id} className="flex items-center justify-between p-2 rounded-md bg-gray-900/50">
                <span className="text-gray-300 truncate max-w-[300px]">{article.title}</span>
                <div className="flex items-center gap-2">
                  <span className={`px-2 py-0.5 text-xs font-semibold rounded-full ${
                    article.status === 'published' ? 'bg-green-500/20 text-green-400' : 'bg-gray-500/20 text-gray-400'
                  }`}>
                    {article.status || 'draft'}
                  </span>
                  <Link to={`/admin/edit/articles/${article.id}`}>
                    <Button variant="ghost" size="icon" className="h-8 w-8 text-gray-400 hover:text-white">
                      <Edit className="h-4 w-4" />
                    </Button>
                  </Link>
                  <Button variant="ghost" size="icon" className="h-8 w-8 text-gray-400 hover:text-red-500" onClick={() => deleteMutation.mutate(article.id)}>
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-gray-500 text-center py-4">No articles in this section.</p>
        )}
      </CardContent>
    </Card>
  );
};

// Main Dashboard Component
export default function AdminDashboard() {
  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: fetchAdminStats,
  });

  return (
    <div className="space-y-8 p-4 sm:p-6 bg-gray-900 text-gray-200 rounded-lg">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">Content Dashboard</h1>
          <p className="text-gray-400 mt-1">Manage all your articles from one place.</p>
        </div>
        <Link to="/admin/edit/articles/new">
          <Button className="bg-indigo-600 hover:bg-indigo-700 text-white">
            <PlusCircle className="mr-2 h-4 w-4" />
            Create Article
          </Button>
        </Link>
      </div>

      {/* Stats Overview */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <Card className="bg-gray-800/50 border-gray-700/80">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-400">Total Articles</p>
                <p className="text-2xl font-bold text-white">{stats?.articles.total || 0}</p>
              </div>
              <Newspaper className="h-8 w-8 text-gray-600" />
            </div>
          </CardContent>
        </Card>
        <Card className="bg-gray-800/50 border-gray-700/80">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-400">Published</p>
                <p className="text-2xl font-bold text-green-400">{stats?.articles.published || 0}</p>
              </div>
              <Star className="h-8 w-8 text-gray-600" />
            </div>
          </CardContent>
        </Card>
        <Card className="bg-gray-800/50 border-gray-700/80">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-400">Drafts</p>
                <p className="text-2xl font-bold text-yellow-400">{stats?.articles.drafts || 0}</p>
              </div>
              <Zap className="h-8 w-8 text-gray-600" />
            </div>
          </CardContent>
        </Card>
        <Card className="bg-gray-800/50 border-gray-700/80">
          <CardContent className="p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-sm text-gray-400">System</p>
                <p className="text-2xl font-bold text-blue-400">{stats?.system.uptime || 'running'}</p>
              </div>
              <Zap className="h-8 w-8 text-gray-600" />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Article Sections */}
      <div className="space-y-6">
        <ArticleListSection 
          title="All Articles" 
          icon={<Newspaper />} 
          filterStatus="all" 
        />
        <ArticleListSection 
          title="Published" 
          icon={<Star />} 
          filterStatus="published" 
        />
        <ArticleListSection 
          title="Drafts" 
          icon={<Zap />} 
          filterStatus="draft" 
        />
      </div>
    </div>
  );
}