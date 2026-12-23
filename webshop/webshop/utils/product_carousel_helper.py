import frappe
from frappe import _
from webshop.webshop.utils.utils import format_currency_value
from erpnext.utilities.product import get_price

def _get_abbr(name):
    """Create abbreviation from name"""
    return ''.join([w[0].upper() for w in (name or '').split()]) if name else ""

def _format_carousel_item(item):
    """Format a single item for carousel display"""
    formatted_item = {
        "name": item.get("name"),
        "web_item_name": item.get("web_item_name"),
        "item_name": item.get("item_name"),
        "item_code": item.get("item_code"),
        "website_image": item.get("website_image"),
        "route": item.get("route"),
        "item_group": item.get("item_group"),
        "brand": item.get("brand"),
        "description": item.get("short_description") or item.get("web_long_description", ""),
        "has_variants": item.get("has_variants"),
        "item_condition": item.get("item_condition"),  # //// Neoffice — second-hand badge
        "has_video": item.get("has_video"),  # //// Neoffice — play badge (2026-09-13)
        "abbr": _get_abbr(item.get("web_item_name") or item.get("item_name"))
    }
    
    # Add price information if available
    if item.get("formatted_price"):
        formatted_item.update({
            "price": item.get("price_list_rate"),
            "currency": item.get("currency"),
            "formatted_price": item.get("formatted_price")
        })
        
        # Add discount information if available
        if item.get("formatted_mrp"):
            formatted_item.update({
                "formatted_mrp": item.get("formatted_mrp"),
                "compare_at_price": item.get("compare_at_price"),
                "discount": item.get("discount"),
                "discount_percent": item.get("discount_percent", 0),
                "is_promotion": True
            })
    elif item.get("price_list_rate"):
        # For items from direct SQL query
        formatted_item.update({
            "price": item.get("price_list_rate"),
            "currency": item.get("currency", "CHF"),
            "formatted_price": format_currency_value(item.get("price_list_rate"), currency=item.get("currency", "CHF"))
        })
    
    return formatted_item

# //// Neoffice — `brand` added to the signature (2026-09-16): this fast path took an item group
# //// but no brand, so the default sort silently drew the whole shop. See the condition below.
def _get_new_arrivals_optimized(limit, item_group=None, exclude_items=None, brand=None):
    """Optimized query for new arrivals carousel"""
    # Get settings
    settings = frappe.get_cached_doc("Webshop Settings")
    if not settings.enabled:
        return []
    
    # //// Neoffice multi-site — the site's price list wins (carousels).
    from webshop.webshop.multi_site import effective_price_list

    price_list = (
        effective_price_list(settings.price_list)
        or frappe.db.get_value("Selling Settings", None, "selling_price_list")
        or "Standard Selling"
    )
    currency = frappe.get_cached_value("Price List", price_list, "currency") or "CHF"
    
    # Build conditions
    # Exclude variants: show only templates (has_variants=1) and standalone
    # items (variant_of is NULL). Otherwise each size/color becomes its own
    # carousel card and we get 8x "Alpine Parka" instead of one.
    conditions = [
        "wi.published = 1",
        "wi.sold = 0",  # //// Neoffice — a sold used unit is out of the catalogue: every surface shows what the listing shows (2026-09-14)
        "(wi.variant_of IS NULL OR wi.variant_of = '')",
    ]
    # //// Neoffice multi-site: scope to the current site
    from webshop.webshop.multi_site import site_sql_predicate
    _site_pred = site_sql_predicate("wi")
    if _site_pred:
        conditions.append(_site_pred)
    # //// Neoffice — a gift card stays out of a carousel when the shop does not sell
    # //// one, exactly as it now stays out of the catalogue (see product_data_engine
    # //// query.py). Otherwise switching the feature off cleared the listing but left
    # //// the card on the home page.
    from frappe.utils import cint as _cint

    if not _cint(frappe.db.get_single_value("Webshop Settings", "enable_gift_cards")):
        conditions.append("IFNULL(wi.is_gift_card, 0) = 0")
    params = {
        "price_list": price_list,
        "limit": limit + 10,  # Get a few extra in case of filtering
        "site_day": frappe.utils.nowdate(),  # //// Neoffice — see the query below
    }

    if item_group:
        conditions.append("wi.item_group = %(item_group)s")
        params["item_group"] = item_group

    # //// Neoffice — the brand filters here too (2026-09-16). This fast path is taken for the
    # //// DEFAULT sort ("creation"), and it took item_group but never brand: a carousel asked for
    # //// one brand drew the whole shop's newest articles instead, silently — the worst shape of
    # //// wrong, since it draws products and only the wrong ones. Only the slow ProductQuery path
    # //// honoured it, so the filter appeared to work whenever the author also changed the sort.
    if brand:
        conditions.append("wi.brand = %(brand)s")
        params["brand"] = brand

    where_clause = " AND ".join(conditions)
    
    # Optimized query for new arrivals with prices
    query = """
        SELECT 
            wi.name,
            wi.web_item_name,
            wi.item_name,
            wi.item_code,
            wi.item_condition,
            # //// Neoffice — the play badge of the tile (utils/videos.py)
            wi.has_video,
            wi.website_image,
            # //// Neoffice — variant_of fetched so a variant without a picture can inherit
            # //// its template's (40952f3117, utils/variant_image.py)
            wi.variant_of,
            wi.route,
            wi.item_group,
            wi.brand,
            wi.short_description,
            wi.has_variants,
            wi.creation,
            ip.price_list_rate,
            ip.currency
        FROM `tabWebsite Item` wi
        LEFT JOIN `tabItem Price` ip ON ip.item_code = wi.item_code 
            AND ip.price_list = %(price_list)s
            AND ip.selling = 1
            -- //// Neoffice — the day of the site, not the server's (utils/site_day.py)
            AND IFNULL(ip.valid_from, '2000-01-01') <= %(site_day)s
            AND IFNULL(ip.valid_upto, '2100-01-01') >= %(site_day)s
        WHERE {where_clause}
        ORDER BY wi.creation DESC
        LIMIT %(limit)s
    """.format(where_clause=where_clause)
    
    items = frappe.db.sql(query, params, as_dict=True)
    # //// Neoffice — a variant in a carousel shows its template's picture when it has
    # //// none of its own (utils/variant_image.py)
    from webshop.webshop.utils.variant_image import inherit_template_images

    inherit_template_images(items)

    # Format items
    formatted_items = []
    for item in items:
        if exclude_items and item.item_code in exclude_items:
            continue
        
        # Add currency for consistent formatting
        if item.price_list_rate:
            item["currency"] = currency
            
        formatted_items.append(_format_carousel_item(item))
        
        # Stop when we have enough items
        if len(formatted_items) >= limit:
            break
    
    return formatted_items

def get_carousel_items(item_group=None, only_promotions=False, limit=20, 
                       sort_by="modified", sort_order="desc", brand=None, 
                       exclude_items=None, search_term=None, use_cache=False,
                       cache_ttl=3600):
    """
    Helper function to get formatted products for the carousel.
    
    Args:
        item_group (str, optional): Filter by specific product group
        only_promotions (bool, optional): Display only promotional products
        limit (int, optional): Maximum number of articles to retrieve
        sort_by (str, optional): Field for sorting
        sort_order (str, optional): Sorting direction ('asc' or 'desc')
        brand (str, optional): Filter by brand
        exclude_items (list, optional): List of item codes to exclude
        search_term (str, optional): Search term
        use_cache (bool, optional): Whether to use cache (default: False)
        cache_ttl (int, optional): Cache time to live in seconds (default: 3600 = 1 hour)
        
    Returns:
        list: Articles formatted for carousel display
    """
    # Import cache manager
    from webshop.webshop.utils.carousel_cache import CarouselCacheManager
    
    # Check if cache should be used
    if use_cache:
        cache_manager = CarouselCacheManager()
        
        # Generate cache key based on all parameters
        cache_params = {
            "item_group": item_group,
            "only_promotions": only_promotions,
            "limit": limit,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "brand": brand,
            "exclude_items": exclude_items,
            "search_term": search_term
        }
        
        cache_key = cache_manager.generate_cache_key(**cache_params)
        
        # Try to get from cache
        cached_items = cache_manager.get_from_cache(cache_key)
        if cached_items is not None:
            return cached_items
    
    # For new arrivals without promotions, use optimized direct query
    if sort_by in ["creation", "modified"] and not only_promotions and not search_term:
        # //// Neoffice — the brand is handed to the fast path too (2026-09-16), so it is not lost
        # //// for the DEFAULT sort; only the slow ProductQuery branch below honoured it before.
        items = _get_new_arrivals_optimized(limit, item_group, exclude_items, brand)
    else:
        # For all other cases, use ProductQuery
        from webshop.webshop.product_data_engine.query import ProductQuery
        
        # Build field filters
        fields = {}
        if only_promotions:
            # //// Neoffice — every discounted product. ProductQuery reads the first value of this
            # //// filter as a ceiling ("20% and below", c3ba31203f): [10, 90] left a row of
            # //// promotions holding only the products at 10% or less, one product on a real shop.
            fields["discount"] = [100]
        if brand:
            fields["brand"] = brand
        
        # Initialize query engine with optimized limit
        engine = ProductQuery()
        engine.page_length = limit * 2  # Get double to account for post-filtering
        
        # Execute query
        result = engine.query(
            fields=fields,
            search_term=search_term,
            item_group=item_group,
            start=0,
            sort_order={
                "creation": "new_arrivals",
                "modified": "new_arrivals",
                "price": "price_low_to_high",
                "ranking": "relevance"
            }.get(sort_by, "relevance")
        )
        
        # Format and filter items
        items = []
        for item in result.get("items", []):
            # Skip excluded items
            if exclude_items and item.get("item_code") in exclude_items:
                continue
                
            formatted_item = _format_carousel_item(item)
            items.append(formatted_item)
            
            # Stop when we have enough
            if len(items) >= limit:
                break
    
    # //// Neoffice — multilingual lot 1 (neoffice-maintenance#2029): translated before the cache write, so each language's entry holds its own text
    from webshop.webshop.utils.localized import localize_items

    localize_items(items)

    # Cache the results if cache is enabled
    if use_cache and 'cache_manager' in locals():
        cache_manager.set_cache(cache_key, items, cache_ttl)
    
    return items

def get_related_items(item_code, limit=4):
    """
    Get related items based on the same item group
    
    Args:
        item_code (str): Current item code
        limit (int): Maximum number of related items to return
        
    Returns:
        list: Related items for the carousel
    """
    try:
        # Get current item details
        current_item = frappe.get_doc("Website Item", {"item_code": item_code})
        
        # Get items from the same group, excluding the current item
        return get_carousel_items(
            item_group=current_item.item_group,
            limit=limit,
            exclude_items=[item_code]
        )
    except Exception as e:
        frappe.log_error( "Carousel Error", f"Error getting related items for {item_code}: {str(e)}")
        return []

def render_product_carousel(carousel_item_group=None, only_promotions=False, limit=20, 
                            sort_by="modified", sort_order="desc", carousel_title=None,
                            brand=None, carousel_id=None, context=None):
    """
    Render a product carousel with specified filters
    
    Args:
        carousel_item_group (str, optional): Filter by specific product group
        only_promotions (bool, optional): Display only promotional products
        limit (int, optional): Maximum number of articles to retrieve
        sort_by (str, optional): Field for sorting
        sort_order (str, optional): Sorting direction ('asc' or 'desc')
        carousel_title (str, optional): Title for the carousel
        brand (str, optional): Filter by brand
        carousel_id (str, optional): Custom ID for the carousel
        context (dict, optional): Jinja template context

    Returns:
        str: HTML rendered for the carousel
    """
    # Get carousel items
    carousel_items = get_carousel_items(
        item_group=carousel_item_group,
        only_promotions=only_promotions,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order,
        brand=brand
    )
    
    # Generate a unique ID if not provided
    if not carousel_id:
        import uuid
        carousel_id = f"carousel-{str(uuid.uuid4())[:8]}"
    
    # Create or get context for the carousel
    if context is None:
        try:
            # Try to get the current context from Frappe
            context = frappe._dict(frappe.get_hooks("context") or {})
        except:
            # If failure, create an empty context
            context = frappe._dict({})
    else:
        # If a context is provided, copy it to avoid modifying the original
        # We make a shallow copy to avoid errors with non-copyable objects
        try:
            context = frappe._dict({k: v for k, v in context.items() if not k.startswith('_')})
        except:
            # If failure, create a new context
            context = frappe._dict({})
    
    # //// Neoffice — a variant sold on its model's page links that page opened on it (decision D-1,
    # //// seo/variants.py), read after the cache: the link depends on the site being served
    from webshop.webshop.seo.variants import link_variants_to_models

    link_variants_to_models(carousel_items)

    # Update context with carousel items
    context.update({
        "website_items": carousel_items,  # Use website_items for compatibility with existing template
        # //// Neoffice — the source string in English (it was French); fr.po carries the French
        "carousel_title": carousel_title or _("Featured products"),
        "carousel_id": carousel_id
    })
    
    # Render the template
    return frappe.render_template("webshop/templates/includes/product_carousel.html", context)