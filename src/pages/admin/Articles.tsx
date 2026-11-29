import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Button } from '@/components/ui/button';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Link } from 'react-router-dom';
import { useToast } from '@/components/ui/use-toast';
import { Edit, Trash2, FileText, Clock } from 'lucide-react';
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

interface PaginatedResponse {
  articles: Article[];
  total: number;
  page: number;
  limit: number;
  totalPages: number;
}

// Fetcher - Uses Flask backend
async function fetchArticles(params?: { status?: string; page?: number; limit?: number }): Promise<PaginatedResponse> {
  return api.listArticles(params);
}

async function deleteArticle(id: string): Promise<void> {
  await api.deleteArticle(id);
}

export default function AdminArticles() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState<'all' | 'draft' | 'published'>('all');
  const limit = 20;

  const { data, isLoading, error } = useQuery<PaginatedResponse, Error>({
    queryKey: ['admin-articles', page, status],
    queryFn: () => fetchArticles({ status, page, limit }),
  });

  const articles = data?.articles || [];
  const total = data?.total || 0;
  const totalPages = data?.totalPages || 1;

  const deleteMutation = useMutation<void, Error, string>({ 
    mutationFn: async (articleId: string) => {
      await deleteArticle(articleId);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-articles', page, status] });
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] });
      toast({ title: 'Success', description: 'Article deleted successfully.' });
    },
    onError: (error: Error) => {
      toast({ title: 'Error', description: error.message, variant: 'destructive' });
    },
  });

  const handleDelete = (articleId: string) => {
    if (window.confirm('Are you sure you want to delete this article?')) {
      deleteMutation.mutate(articleId);
    }
  };

  if (isLoading) {
    return <div className="flex justify-center items-center h-32">Loading articles...</div>;
  }

  if (error) {
    return <div className="text-red-500">Failed to load articles: {error.message}</div>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div className="flex items-center gap-4">
          <h1 className="text-2xl font-bold">Manage Articles</h1>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as 'all' | 'draft' | 'published')}
            className="bg-gray-800 border-gray-600 text-white px-3 py-1.5 rounded-lg text-sm focus:ring-2 focus:ring-primary"
          >
            <option value="all">All</option>
            <option value="published">Published</option>
            <option value="draft">Draft</option>
          </select>
        </div>
        <Button asChild>
          <Link to="/admin/edit/articles/new">
            <FileText className="mr-2 h-4 w-4" />
            New Article
          </Link>
        </Button>
      </div>

      <div className="border rounded-lg overflow-hidden bg-gray-800/50">
        <Table>
          <TableHeader>
            <TableRow className="bg-gray-900/50">
              <TableHead className="w-8">#</TableHead>
              <TableHead>Title</TableHead>
              <TableHead>Category</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Word Count</TableHead>
              <TableHead>Created</TableHead>
              <TableHead>Updated</TableHead>
              <TableHead className="text-right w-32">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {articles.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8} className="text-center py-8 text-gray-500">
                  No articles found.
                </TableCell>
              </TableRow>
            ) : (
              articles.map((article, index) => (
                <TableRow key={article.id}>
                  <TableCell className="text-gray-400 text-sm">
                    {(page - 1) * limit + index + 1}
                  </TableCell>
                  <TableCell className="font-medium max-w-[400px] truncate">{article.title}</TableCell>
                  <TableCell>{article.category || '—'}</TableCell>
                  <TableCell>
                    <span className={`px-2 py-0.5 text-xs font-semibold rounded-full ${
                      article.status === 'published' 
                        ? 'bg-green-500/20 text-green-400' 
                        : 'bg-gray-500/20 text-gray-400'
                    }`}>
                      {article.status || 'draft'}
                    </span>
                  </TableCell>
                  <TableCell className="text-sm">
                    {article.wordCount ? `${article.wordCount.toLocaleString()} words` : '—'}
                  </TableCell>
                  <TableCell className="text-sm">
                    {article.createdAt ? new Date(article.createdAt).toLocaleDateString() : '—'}
                  </TableCell>
                  <TableCell className="text-sm">
                    {article.updatedAt ? new Date(article.updatedAt).toLocaleDateString() : '—'}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end space-x-2">
                      <Button variant="outline" size="sm" asChild>
                        <Link to={`/admin/edit/articles/${article.id}`}>
                          <Edit className="mr-1 h-3 w-3" />
                          Edit
                        </Link>
                      </Button>
                      <Button 
                        variant="destructive" 
                        size="sm" 
                        onClick={() => handleDelete(article.id)} 
                        disabled={deleteMutation.isPending}
                      >
                        <Trash2 className="mr-1 h-3 w-3" />
                        Delete
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              )))}
          </TableBody>
        </Table>
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-between">
          <p className="text-sm text-gray-400">
            Page {page} of {totalPages} — {total} total articles
          </p>
          <div className="flex space-x-2">
            <Button 
              variant="outline" 
              size="sm" 
              onClick={() => setPage(p => Math.max(1, p - 1))}
              disabled={page === 1}
            >
              Previous
            </Button>
            <Button 
              variant="outline" 
              size="sm" 
              onClick={() => setPage(p => Math.min(totalPages, p + 1))}
              disabled={page === totalPages}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

import { useState } from 'react';