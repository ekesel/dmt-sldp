"use client";

import React, { useEffect, useRef, useState } from 'react';
import PostCard from '../../../components/newsfeedUI/PostCard';
import PostModal from '../../../components/newsfeedUI/PostModal';
import CreatePostButton from '../../../components/newsfeedUI/CreatePostButton';
import { useNewsfeedQuery } from '../../../hooks/useNewsfeedQuery';
import { useCreatePostMutation, useUpdatePostMutation, useDeletePostMutation, useUploadImageMutation } from '../../../hooks/useNewsfeedMutations';
import { Post } from '../../../types/newsfeed';
import { useAuth } from '../../../context/AuthContext';
import { usePermissions } from '../../../hooks/usePermissions';
import { useSearchParams } from 'next/navigation';

const NewsfeedPage = () => {
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [editingPost, setEditingPost] = useState<Post | null>(null);
    const { user } = useAuth();
    
    const searchParams = useSearchParams();
    const postIdStr = searchParams?.get("post_id");
    const parsedPostId = postIdStr ? parseInt(postIdStr, 10) : null;
    const targetPostId = Number.isNaN(parsedPostId) ? null : parsedPostId;

    const { posts, loading, loadMorePosts, hasNextPage } = useNewsfeedQuery(targetPostId);
    const autoLoadedLenRef = useRef<number>(0);

    useEffect(() => {
        autoLoadedLenRef.current = 0;
    }, [targetPostId]);

    useEffect(() => {
        if (
            targetPostId !== null &&
            !loading &&
            hasNextPage &&
            posts.length > 0 &&
            !posts.some((p) => p.post_id === targetPostId) &&
            autoLoadedLenRef.current !== posts.length
        ) {
            autoLoadedLenRef.current = posts.length;
            loadMorePosts();
        }
    }, [targetPostId, loading, hasNextPage, posts, loadMorePosts]);
    const { mutateAsync: createPostMutation } = useCreatePostMutation();
    const { mutateAsync: updatePostMutation } = useUpdatePostMutation();
    const { mutateAsync: deletePostMutation } = useDeletePostMutation();
    const { mutateAsync: uploadImage } = useUploadImageMutation();

    const createPost = async (title: string, content: string, category: string, imageId?: string | null) => {
        await createPostMutation({ title, content, category, imageId: imageId || undefined });
    };

    const updatePost = async (id: number, title?: string, content?: string, category?: string, imageId?: string | null) => {
        await updatePostMutation({ id, title, content, category, imageId });
    };

    const deletePost = async (id: number) => {
        await deletePostMutation(id);
    };

    // Role-based access control check
    const { isManager } = usePermissions();

    const handleEdit = (post: Post) => {
        setEditingPost(post);
        setIsModalOpen(true);
    };

    const handleCloseModal = () => {
        setIsModalOpen(false);
        setEditingPost(null);
    };

    const hasFoundTargetPost = targetPostId !== null && posts.some((p) => p.post_id === targetPostId);
    const isLocatingPost = targetPostId !== null && !hasFoundTargetPost && (loading || hasNextPage);

    if (loading && posts.length === 0) {
        return <div className="min-h-full flex items-center justify-center text-muted-foreground py-20">Loading feed...</div>;
    }

    if (isLocatingPost) {
        return (
            <div className="min-h-full flex flex-col items-center justify-center gap-3 text-muted-foreground py-20">
                <div className="w-7 h-7 rounded-full border-2 border-primary/30 border-t-primary animate-spin" />
                <span className="text-sm font-medium">Locating post...</span>
            </div>
        );
    }

    return (
        <div className="min-h-full bg-background text-foreground selection:bg-primary/30 overflow-x-hidden">
            <main className="flex justify-center max-w-screen-xl mx-auto py-4 sm:py-10 px-2.5 sm:px-4">
                {/* Main Feed Content - Centered and focused */}
                <div className="w-full max-w-[850px]">
                    <div className="flex items-center justify-between mb-4 sm:mb-10 gap-3">
                        <h1 className="text-xl sm:text-3xl font-bold tracking-tight">Newsfeed</h1>

                        {/* Standalone Create Post Button - Only for managers */}
                        {isManager && (
                            <CreatePostButton
                                onClick={() => {
                                    setEditingPost(null);
                                    setIsModalOpen(true);
                                }}
                            />
                        )}
                    </div>

                    {/* Posts List - Starts immediately after header now */}
                    <div className="flex flex-col">
                        {posts.length === 0 ? (
                            <div className="text-center p-8 bg-card border border-border rounded-xl shadow-sm text-muted-foreground w-full">No posts available</div>
                        ) : (
                            <>
                                {posts.map((post, idx) => (
                                    <PostCard
                                        key={post.post_id || idx}
                                        post={post}
                                        onEdit={handleEdit}
                                        onDelete={deletePost}
                                    />
                                ))}
                                {hasNextPage && (
                                    <div className="flex justify-center p-4 mb-8">
                                        <button onClick={loadMorePosts} className="bg-muted text-foreground hover:bg-muted/80 px-4 py-2 rounded-lg font-medium transition-colors">
                                            Load More
                                        </button>
                                    </div>
                                )}
                            </>
                        )}
                    </div>
                </div>
            </main>

            {/* Post Modal */}
            <PostModal
                isOpen={isModalOpen}
                onClose={handleCloseModal}
                userProfile={user}
                editingPost={editingPost}
                createPost={createPost}
                updatePost={updatePost}
                uploadImage={uploadImage}
            />
        </div>
    );
};

export default NewsfeedPage;
