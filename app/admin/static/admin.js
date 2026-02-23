/**
 * Admin UI JavaScript
 * Minimal JS for enhanced interactivity beyond HTMX
 */

// Format timestamps as relative time (e.g., "2 minutes ago")
function formatTimeAgo(timestamp) {
    const now = Date.now();
    const diff = now - timestamp;

    const seconds = Math.floor(diff / 1000);
    const minutes = Math.floor(seconds / 60);
    const hours = Math.floor(minutes / 60);
    const days = Math.floor(hours / 24);

    if (days > 0) return `${days} day${days > 1 ? 's' : ''} ago`;
    if (hours > 0) return `${hours} hour${hours > 1 ? 's' : ''} ago`;
    if (minutes > 0) return `${minutes} minute${minutes > 1 ? 's' : ''} ago`;
    if (seconds > 10) return `${seconds} seconds ago`;
    return 'just now';
}

// Update all timeago elements
function updateTimeAgo() {
    document.querySelectorAll('time.timeago').forEach(el => {
        const timestamp = parseInt(el.getAttribute('datetime'));
        if (timestamp) {
            el.textContent = formatTimeAgo(timestamp);
        }
    });
}

// Format numbers with thousands separators
function formatNumber(num) {
    return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', function() {
    // Update timeago elements
    updateTimeAgo();

    // Update every 10 seconds
    setInterval(updateTimeAgo, 10000);

    // Format numbers
    document.querySelectorAll('[data-format="number"]').forEach(el => {
        const num = parseInt(el.textContent);
        if (!isNaN(num)) {
            el.textContent = formatNumber(num);
        }
    });
});

// Handle HTMX events
document.body.addEventListener('htmx:afterSwap', function(event) {
    // Update timeago elements after HTMX swap
    updateTimeAgo();

    // Format numbers after swap
    event.detail.target.querySelectorAll('[data-format="number"]').forEach(el => {
        const num = parseInt(el.textContent);
        if (!isNaN(num)) {
            el.textContent = formatNumber(num);
        }
    });
});

// Confirmation dialogs
function confirmDelete(message) {
    return confirm(message || 'Are you sure you want to delete this?');
}

// Toggle visibility
function toggleElement(elementId) {
    const el = document.getElementById(elementId);
    if (el) {
        el.style.display = el.style.display === 'none' ? 'block' : 'none';
    }
}

// Copy to clipboard
function copyToClipboard(text) {
    navigator.clipboard.writeText(text).then(
        function() {
            console.log('Copied to clipboard');
        },
        function(err) {
            console.error('Failed to copy: ', err);
        }
    );
}

// Export functions for use in templates
window.adminUI = {
    formatTimeAgo,
    formatNumber,
    confirmDelete,
    toggleElement,
    copyToClipboard
};
