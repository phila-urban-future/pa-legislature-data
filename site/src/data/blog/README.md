# Blog approvals

A daily post on the blog is published only when a file for its date is in this folder:

    src/data/blog/2026-12-09.toml

    approved = true
    note = "Optional line from CPUF, shown at the top of the post."   # leave out for none

No file, no post. Check a day's draft locally with `BLOG_PREVIEW=1 npm run dev` and open `/blog/<date>/`.
Posts are built from the memo records for that day (lib/blog.ts), so they never need editing by hand.
