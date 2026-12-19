const CLOUDINARY_THUMB_WIDTHS = [600, 900, 1200, 1600];
// Rendered tile width: 3 columns inside the 1380px layout, 2 columns up to 768px, 1 column up to 640px.
const GALLERY_THUMB_SIZES = '(max-width: 640px) 100vw, (max-width: 768px) 50vw, min(33vw, 440px)';
const CLOUDINARY_FULL_TRANSFORMS = 'f_auto,q_auto,w_2200,h_1600,c_limit';
const PATCHWORK_MIN_ROW_SPAN = 10;
const PATCHWORK_MAX_ROW_SPAN = 90;
const SLIDESHOW_INTERVAL_MS = 15000;

function getMinimumRowSpan(aspectRatio) {
    if (aspectRatio >= 2.6) {
        return 4;
    }

    if (aspectRatio >= 1.9) {
        return 6;
    }

    if (aspectRatio >= 1.35) {
        return 8;
    }

    return PATCHWORK_MIN_ROW_SPAN;
}

function buildCloudinaryUrl(publicId, transforms) {
    const encodedPublicId = publicId
        .split('/')
        .map(segment => encodeURIComponent(segment))
        .join('/');

    return `https://res.cloudinary.com/${CLOUDINARY_CLOUD_NAME}/image/upload/${transforms}/${encodedPublicId}`;
}

function buildThumbnailSrcset(publicId) {
    return CLOUDINARY_THUMB_WIDTHS
        .map(width => `${buildCloudinaryUrl(publicId, `f_auto,q_auto,w_${width},c_limit`)} ${width}w`)
        .join(', ');
}

function isValidAspectRatio(value) {
    return Number.isFinite(value) && value > 0;
}

function escapeAttribute(value) {
    return String(value)
        .replace(/&/g, '&amp;')
        .replace(/"/g, '&quot;')
        .replace(/</g, '&lt;');
}

function formatPhotoCaption(title, location) {
    return [title, location].map(part => part?.trim()).filter(Boolean).join(' \u2022 ');
}

function shufflePhotos(items) {
    const shuffled = [...items];

    for (let i = shuffled.length - 1; i > 0; i -= 1) {
        const j = Math.floor(Math.random() * (i + 1));
        [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }

    return shuffled;
}

function renderGallery() {
    const gallery = document.getElementById('gallery');

    if (!gallery) {
        return;
    }

    if (!Array.isArray(photos) || photos.length === 0) {
        gallery.innerHTML = '<p>No photos configured yet.</p>';
        return;
    }

    const orderedPhotos = RANDOMIZE_PHOTO_ORDER ? shufflePhotos(photos) : photos;

    gallery.innerHTML = orderedPhotos.map(({ publicId, title, location, aspectRatio }) => {
        const fallbackWidth = CLOUDINARY_THUMB_WIDTHS[CLOUDINARY_THUMB_WIDTHS.length - 2];
        const thumbnailSrc = buildCloudinaryUrl(publicId, `f_auto,q_auto,w_${fallbackWidth},c_limit`);
        const fullImageSrc = buildCloudinaryUrl(publicId, CLOUDINARY_FULL_TRANSFORMS);
        const caption = formatPhotoCaption(title, location);
        const hasRatio = isValidAspectRatio(aspectRatio);
        // width/height let the browser reserve the tile's space before the image arrives.
        const ratioAttributes = hasRatio
            ? ` data-aspect-ratio="${aspectRatio}"`
            : '';
        const sizeAttributes = hasRatio
            ? ` width="1000" height="${Math.round(1000 / aspectRatio)}"`
            : '';

        return `
            <button type="button" class="gallery-item" data-public-id="${escapeAttribute(publicId)}" data-src="${escapeAttribute(fullImageSrc)}" data-caption="${escapeAttribute(caption)}"${ratioAttributes}>
                <img src="${escapeAttribute(thumbnailSrc)}" srcset="${escapeAttribute(buildThumbnailSrcset(publicId))}" sizes="${GALLERY_THUMB_SIZES}"${sizeAttributes} alt="${escapeAttribute(caption)}" loading="lazy" decoding="async">
                <span class="gallery-caption" aria-hidden="true">${escapeAttribute(caption)}</span>
            </button>
        `;
    }).join('');
}

function getGalleryMetrics(gallery) {
    const galleryStyles = window.getComputedStyle(gallery);
    const firstItem = gallery.querySelector('.gallery-item');

    return {
        rowHeight: parseFloat(galleryStyles.getPropertyValue('grid-auto-rows')),
        rowGap: parseFloat(galleryStyles.getPropertyValue('row-gap')),
        // Every item spans one equal-width column, so one measurement serves them all.
        itemWidth: firstItem ? firstItem.getBoundingClientRect().width : 0
    };
}

function layoutGalleryItem(item, metrics) {
    const aspectRatio = parseFloat(item.dataset.aspectRatio);

    if (!isValidAspectRatio(aspectRatio)) {
        return;
    }

    item.dataset.orientation = aspectRatio > 1.15 ? 'landscape' : aspectRatio < 0.85 ? 'portrait' : 'square';

    const { rowHeight, rowGap, itemWidth } = metrics;

    // The single-column mobile layout uses auto rows and needs no span.
    if (!rowHeight || !itemWidth) {
        return;
    }

    const borderAdjustment = 2;
    const expectedCardHeight = (itemWidth / aspectRatio) + borderAdjustment;
    const minimumRowSpan = getMinimumRowSpan(aspectRatio);

    const rowSpan = Math.max(
        minimumRowSpan,
        Math.min(
            PATCHWORK_MAX_ROW_SPAN,
            Math.ceil((expectedCardHeight + rowGap) / (rowHeight + rowGap))
        )
    );

    item.style.setProperty('--row-span', String(rowSpan));
}

function layoutGalleryItems() {
    const gallery = document.getElementById('gallery');

    if (!gallery) {
        return;
    }

    const metrics = getGalleryMetrics(gallery);
    gallery.querySelectorAll('.gallery-item').forEach(item => layoutGalleryItem(item, metrics));
}

function syncAspectRatioFromImage(image) {
    const item = image.closest('.gallery-item');

    if (!item || !image.naturalWidth || !image.naturalHeight) {
        return;
    }

    const actualRatio = image.naturalWidth / image.naturalHeight;
    const storedRatio = parseFloat(item.dataset.aspectRatio);

    // Corrects missing or stale aspectRatio values in photos.js once the real image is known.
    if (isValidAspectRatio(storedRatio) && Math.abs(actualRatio - storedRatio) / storedRatio < 0.01) {
        return;
    }

    item.dataset.aspectRatio = String(actualRatio);
    layoutGalleryItem(item, getGalleryMetrics(item.parentElement));
}

function initializePatchworkLayout() {
    layoutGalleryItems();

    document.querySelectorAll('.gallery-item img').forEach(image => {
        if (image.complete) {
            syncAspectRatioFromImage(image);
            return;
        }

        image.addEventListener('load', () => syncAspectRatioFromImage(image), { once: true });
    });

    window.addEventListener('resize', () => {
        window.requestAnimationFrame(layoutGalleryItems);
    });
}

// Lightbox functionality
class PhotoGallery {
    constructor() {
        this.lightbox = document.getElementById('lightbox');
        this.lightboxImg = document.getElementById('lightbox-img');
        this.caption = document.getElementById('caption');
        this.closeButton = this.lightbox.querySelector('.close');
        this.galleryItems = document.querySelectorAll('.gallery-item');
        this.currentIndex = 0;
        this.slideshowTimer = null;
        this.slideshowActive = false;
        this.playButton = document.getElementById('slideshow-play');
        this.preloadedImages = [];

        this.init();
    }

    init() {
        // Add click listeners to gallery items
        this.galleryItems.forEach((item, index) => {
            item.addEventListener('click', () => this.openSelectedPhoto(index));
        });

        if (this.playButton) {
            this.playButton.addEventListener('click', () => this.startSlideshow());
        }

        // Close button
        this.closeButton.addEventListener('click', () => this.closeLightbox());

        // Navigation
        this.lightbox.querySelector('.prev').addEventListener('click', () => this.prevImage());
        this.lightbox.querySelector('.next').addEventListener('click', () => this.nextImage());

        // Keyboard navigation
        document.addEventListener('keydown', (e) => this.handleKeyboard(e));

        // Close on background click
        this.lightbox.addEventListener('click', (e) => {
            if (e.target === this.lightbox) {
                this.closeLightbox();
            }
        });

        // Touch support for mobile
        this.addTouchSupport();
    }

    clearSelectedItem() {
        this.galleryItems.forEach(item => item.classList.remove('is-selected'));
    }

    setSelectedItem(index) {
        this.clearSelectedItem();
        const selectedItem = this.galleryItems[index];

        if (selectedItem) {
            selectedItem.classList.add('is-selected');
        }
    }

    openSelectedPhoto(index) {
        this.stopSlideshow();
        this.openLightbox(index);
    }

    openPhotoById(publicId) {
        const index = Array.from(this.galleryItems).findIndex(item => item.dataset.publicId === publicId);

        if (index === -1) {
            throw new Error(`Photo not found in gallery: ${publicId}`);
        }

        this.openSelectedPhoto(index);
    }

    startSlideshow() {
        if (!this.galleryItems.length) {
            return;
        }

        this.stopSlideshow();
        this.slideshowActive = true;
        this.openLightbox(Math.floor(Math.random() * this.galleryItems.length));
        this.scheduleSlideshowAdvance();
    }

    stopSlideshow() {
        this.slideshowActive = false;
        this.clearSlideshowTimer();
    }

    clearSlideshowTimer() {
        if (this.slideshowTimer !== null) {
            window.clearTimeout(this.slideshowTimer);
            this.slideshowTimer = null;
        }
    }

    scheduleSlideshowAdvance() {
        this.clearSlideshowTimer();

        if (!this.slideshowActive) {
            return;
        }

        this.slideshowTimer = window.setTimeout(() => {
            this.nextImage();
        }, SLIDESHOW_INTERVAL_MS);
    }

    // Fetch only the photos one step away, so next/previous feel instant without
    // downloading the whole gallery at full size.
    preloadAdjacentImages() {
        const count = this.galleryItems.length;

        if (count < 2) {
            return;
        }

        const neighbours = [(this.currentIndex + 1) % count, (this.currentIndex - 1 + count) % count];

        this.preloadedImages = neighbours
            .map(index => this.galleryItems[index]?.getAttribute('data-src'))
            .filter(Boolean)
            .map(src => {
                const image = new Image();
                image.decoding = 'async';
                image.src = src;
                return image;
            });
    }

    // While the viewer is open, everything behind it is inert: it cannot be clicked,
    // focused with Tab, or read by screen readers.
    setBackgroundInert(inert) {
        Array.from(document.body.children)
            .filter(element => element !== this.lightbox && element.tagName !== 'SCRIPT')
            .forEach(element => {
                element.inert = inert;
            });
    }

    openLightbox(index) {
        const alreadyOpen = this.lightbox.classList.contains('active');

        if (!alreadyOpen) {
            this.previousFocus = document.activeElement;
        }

        this.currentIndex = index;
        this.showCurrentImage();

        if (!alreadyOpen) {
            this.lightbox.classList.add('active');
            this.setBackgroundInert(true);
            document.body.style.overflow = 'hidden';
            this.closeButton.focus();
        }
    }

    closeLightbox() {
        this.stopSlideshow();
        this.lightbox.classList.remove('active');
        this.setBackgroundInert(false);
        document.body.style.overflow = 'auto';
        this.clearSelectedItem();

        // Return focus to the tile of the last photo viewed, so keyboard users continue
        // from where they ended up; otherwise to whatever opened the viewer.
        const returnTarget = this.previousFocus?.classList?.contains('gallery-item')
            ? this.galleryItems[this.currentIndex]
            : this.previousFocus;
        returnTarget?.focus();
    }

    nextImage() {
        this.currentIndex = (this.currentIndex + 1) % this.galleryItems.length;
        this.showCurrentImage();

        if (this.slideshowActive) {
            this.scheduleSlideshowAdvance();
        }
    }

    prevImage() {
        this.currentIndex = (this.currentIndex - 1 + this.galleryItems.length) % this.galleryItems.length;
        this.showCurrentImage();

        if (this.slideshowActive) {
            this.scheduleSlideshowAdvance();
        }
    }

    showCurrentImage() {
        const item = this.galleryItems[this.currentIndex];
        const caption = item.dataset.caption ?? '';

        this.setSelectedItem(this.currentIndex);
        this.lightboxImg.src = item.getAttribute('data-src');
        this.lightboxImg.alt = caption;
        this.caption.textContent = caption;
        this.preloadAdjacentImages();
    }

    handleKeyboard(e) {
        if (!this.lightbox.classList.contains('active')) return;

        switch (e.key) {
            case 'Escape':
                this.closeLightbox();
                break;
            case 'ArrowRight':
                this.nextImage();
                break;
            case 'ArrowLeft':
                this.prevImage();
                break;
        }
    }

    addTouchSupport() {
        let touchStartX = 0;
        let touchEndX = 0;

        this.lightboxImg.addEventListener('touchstart', (e) => {
            touchStartX = e.changedTouches[0].screenX;
        }, false);

        this.lightboxImg.addEventListener('touchend', (e) => {
            touchEndX = e.changedTouches[0].screenX;
            this.handleSwipe();
        }, false);

        const handleSwipe = () => {
            const swipeThreshold = 50;
            if (touchEndX < touchStartX - swipeThreshold) {
                this.nextImage();
            }
            if (touchEndX > touchStartX + swipeThreshold) {
                this.prevImage();
            }
        };

        this.handleSwipe = handleSwipe;
    }
}

// Initialize gallery when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    renderGallery();
    initializePatchworkLayout();
    const gallery = new PhotoGallery();
    new PhotoMap(gallery);
});
