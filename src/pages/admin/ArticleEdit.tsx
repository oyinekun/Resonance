import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { Button } from '@/components/ui/button';
import { Form, FormControl, FormField, FormItem, FormLabel, FormMessage } from '@/components/ui/form';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router-dom';
import { useToast } from '@/components/ui/use-toast';
import { useEffect, useState } from 'react';
import ReactQuill from 'react-quill';
import 'react-quill/dist/quill.snow.css';
import '@/styles/quill-editor.css';
import { api } from '@/lib/api';
import { FileText, Loader2, Save, ArrowLeft } from 'lucide-react';

const articleSchema = z.object({
  title: z.string().min(3, 'Title must be at least 3 characters long.'),
  slug: z.string().min(3, 'Slug must be at least 3 characters long.').regex(/^[a-z0-9-]+$/, 'Slug can only contain lowercase letters, numbers, and hyphens.'),
  excerpt: z.string().optional(),
  body: z.string().min(10, 'Content is too short.'),
  category: z.string().optional(),
  tags: z.union([z.string(), z.array(z.string())]).optional().transform((val) => {
    if (!val) return [];
    if (typeof val === 'string') {
      return val.split(',').map(t => t.trim()).filter(t => t.length > 0);
    }
    return val;
  }),
  status: z.enum(['draft', 'published']).default('draft'),
  is_lead_story: z.boolean().default(false),
  is_featured: z.boolean().default(false),
});

type ArticleFormValues = z.infer<typeof articleSchema>;

// API Functions
const fetchArticle = async (id: string) => {
  return api.getArticle(id);
};

const createArticle = async (data: ArticleFormValues) => {
  return api.createArticle(data);
};

const updateArticle = async ({ id, data }: { id: string; data: ArticleFormValues }) => {
  return api.updateArticle(id, data);
};

const generateSlug = (title: string): string => {
  return title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/(^-|-$)/g, '')
    .substring(0, 100);
};

export default function AdminArticleEdit() {
  const { id } = useParams<{ id: string }>();
  const isEdit = !!id;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const [autoGenerateSlug, setAutoGenerateSlug] = useState(true);

  const { data: article, isLoading: isLoadingArticle, error: articleError } = useQuery({
    queryKey: ['article', id],
    queryFn: () => fetchArticle(id!),
    enabled: isEdit,
    retry: false,
  });

  const form = useForm<ArticleFormValues>({
    resolver: zodResolver(articleSchema),
    defaultValues: {
      title: '',
      slug: '',
      excerpt: '',
      body: '',
      category: '',
      tags: [],
      status: 'draft',
      is_lead_story: false,
      is_featured: false,
    },
  });

  useEffect(() => {
    if (article) {
      form.reset({
        title: article.title || '',
        slug: article.slug || '',
        excerpt: article.excerpt || '',
        body: article.body || '',
        category: article.category || '',
        tags: article.tags || [],
        status: article.status || 'draft',
        is_lead_story: article.is_lead_story || false,
        is_featured: article.is_featured || false,
      });
    }
  }, [article, form]);

  const mutation = useMutation<void, Error, ArticleFormValues>({
    mutationFn: async (values: ArticleFormValues) => {
      if (isEdit && id) {
        await updateArticle({ id, data: values });
      } else {
        await createArticle(values);
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['admin-articles'] });
      queryClient.invalidateQueries({ queryKey: ['admin-stats'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard-articles'] });
      toast({ title: 'Success', description: `Article ${isEdit ? 'updated' : 'created'} successfully.` });
      navigate('/admin/articles');
    },
    onError: (error: Error) => {
      toast({ title: 'Error', description: error.message, variant: 'destructive' });
    },
  });

  const onSubmit = (values: ArticleFormValues) => {
    mutation.mutate(values);
  };

  // Auto-generate slug from title
  const watchTitle = form.watch('title');
  useEffect(() => {
    if (autoGenerateSlug && watchTitle) {
      form.setValue('slug', generateSlug(watchTitle), { shouldValidate: true });
    }
  }, [watchTitle, autoGenerateSlug, form]);

  // Toggle auto-generate when user manually edits slug
  const onSlugChange = (value: string) => {
    if (value && !autoGenerateSlug) return;
    if (value && value !== generateSlug(watchTitle)) {
      setAutoGenerateSlug(false);
    }
  };

  const loading = isEdit ? isLoadingArticle : false;
  const error = isEdit ? articleError : null;

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="text-center py-8 text-red-500">
        <p>Failed to load article: {error.message}</p>
        <Button variant="outline" onClick={() => navigate('/admin/articles')} className="mt-4">
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Articles
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">{isEdit ? 'Edit Article' : 'Create New Article'}</h1>
        <Button variant="outline" onClick={() => navigate('/admin/articles')}>
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to Articles
        </Button>
      </div>
      
      <Form {...form}>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-8">
          {/* Title & Slug */}
          <div className="grid md:grid-cols-3 gap-6">
            <FormField
              control={form.control}
              name="title"
              render={({ field }) => (
                <FormItem className="md:col-span-2">
                  <FormLabel>Title *</FormLabel>
                  <FormControl>
                    <Input 
                      placeholder="Enter article title" 
                      {...field} 
                      onChange={(e) => {
                        field.onChange(e);
                        if (autoGenerateSlug) {
                          form.setValue('slug', generateSlug(e.target.value), { shouldValidate: true });
                        }
                      }}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="slug"
              render={({ field }) => (
                <FormItem>
                  <div className="flex items-center gap-2">
                    <FormLabel>Slug *</FormLabel>
                    <Switch
                      checked={autoGenerateSlug}
                      onCheckedChange={setAutoGenerateSlug}
                      className="ml-2"
                    />
                    <span className="text-xs text-gray-400">Auto-generate</span>
                  </div>
                  <FormControl>
                    <Input 
                      placeholder="unique-article-slug" 
                      {...field} 
                      onChange={(e) => {
                        field.onChange(e);
                        onSlugChange(e.target.value);
                      }}
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
          </div>

          {/* Excerpt */}
          <FormField
            control={form.control}
            name="excerpt"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Excerpt</FormLabel>
                <FormControl>
                  <textarea
                    {...field}
                    rows={3}
                    placeholder="Brief summary for article previews..."
                    className="bg-gray-800 border-gray-600 text-white placeholder:text-gray-500 focus:border-primary focus:ring-primary"
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />

          {/* Body/Content */}
          <FormField
            control={form.control}
            name="body"
            render={({ field }) => (
              <FormItem>
                <FormLabel>Content *</FormLabel>
                <FormControl>
                  <ReactQuill
                    theme="snow"
                    value={field.value}
                    onChange={field.onChange}
                    modules={{
                      toolbar: [
                        ['bold', 'italic', 'underline', 'strike'],
                        ['blockquote', 'code-block'],
                        [{ 'header': 1 }, { 'header': 2 }],
                        [{ 'list': 'ordered' }, { 'list': 'bullet' }],
                        [{ 'script': 'sub' }, { 'script': 'super' }],
                        [{ 'indent': '-1' }, { 'indent': '+1' }],
                        [{ 'direction': 'rtl' }],
                        [{ 'size': ['small', false, 'large', 'huge'] }],
                        [{ 'header': [1, 2, 3, 4, 5, 6, false] }],
                        [{ 'color': [] }, { 'background': [] }],
                        [{ 'font': [] }],
                        [{ 'align': [] }],
                        ['clean'],
                        ['link', 'image', 'video'],
                      ],
                    }}
                  />
                </FormControl>
                <FormMessage />
              </FormItem>
            )}
          />

          {/* Category & Tags */}
          <div className="grid md:grid-cols-2 gap-6">
            <FormField
              control={form.control}
              name="category"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Category</FormLabel>
                  <FormControl>
                    <Input 
                      placeholder="e.g., Technology, Politics, Business" 
                      {...field} 
                    />
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="tags"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Tags (comma-separated)</FormLabel>
                  <FormControl>
                    <Input 
                      placeholder="ai, technology, news" 
                      {...field} 
                    />
                  </FormControl>
                  <FormMessage />
                  <p className="text-xs text-gray-400 mt-1">Enter tags separated by commas</p>
                </FormItem>
              )}
            />
          </div>

          {/* Status & Featured */}
          <div className="grid md:grid-cols-3 gap-6">
            <FormField
              control={form.control}
              name="status"
              render={({ field }) => (
                <FormItem>
                  <FormLabel>Status *</FormLabel>
                  <FormControl>
                    <Select onValueChange={field.onChange} value={field.value}>
                      <FormControl>
                        <SelectTrigger>
                          <SelectValue placeholder="Select status" />
                        </SelectTrigger>
                      </FormControl>
                      <SelectContent>
                        <SelectItem value="draft">Draft</SelectItem>
                        <SelectItem value="published">Published</SelectItem>
                      </SelectContent>
                    </Select>
                  </FormControl>
                  <FormMessage />
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="is_lead_story"
              render={({ field }) => (
                <FormItem className="flex flex-row items-center justify-between rounded-lg border p-4">
                  <div className="space-y-0.5">
                    <FormLabel>Lead Story</FormLabel>
                    <p className="text-xs text-gray-400">Mark as main headline</p>
                  </div>
                  <FormControl>
                    <Switch checked={field.value} onCheckedChange={field.onChange} />
                  </FormControl>
                </FormItem>
              )}
            />
            <FormField
              control={form.control}
              name="is_featured"
              render={({ field }) => (
                <FormItem className="flex flex-row items-center justify-between rounded-lg border p-4">
                  <div className="space-y-0.5">
                    <FormLabel>Featured</FormLabel>
                    <p className="text-xs text-gray-400">Show in featured section</p>
                  </div>
                  <FormControl>
                    <Switch checked={field.value} onCheckedChange={field.onChange} />
                  </FormControl>
                </FormItem>
              )}
            />
          </div>

          {/* Submit Buttons */}
          <div className="flex justify-end space-x-2 pt-4 border-t">
            <Button type="button" variant="outline" onClick={() => navigate('/admin/articles')}>
              <ArrowLeft className="mr-2 h-4 w-4" />
              Cancel
            </Button>
            <Button type="submit" disabled={mutation.isPending} className="bg-primary hover:bg-primary/90">
              {mutation.isPending ? (
                <>
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  Saving...
                </>
              ) : (
                <>
                  <Save className="mr-2 h-4 w-4" />
                  {isEdit ? 'Update Article' : 'Create Article'}
                </>
              )}
            </Button>
          </div>
        </form>
      </Form>
    </div>
  );
}