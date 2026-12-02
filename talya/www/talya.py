from talya.seo import get_public_context
from talya.talya.doctype.talya_website_announcement.talya_website_announcement import active_announcements

no_cache = 1
sitemap = 0


def get_context(context):
	context = get_public_context(context, home=True)
	context.hero_announcements = active_announcements()
	context.hero_slides = context.hero_announcements + context.hero_profiles
	return context
