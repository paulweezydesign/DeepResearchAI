document.addEventListener('DOMContentLoaded', function() {
    // Handle custom category selection
    const categorySelect = document.getElementById('category');
    const otherCategoryContainer = document.getElementById('other-category-container');
    const otherCategoryInput = document.getElementById('other-category');
    const scrapeForm = document.getElementById('scrape-form');

    if (categorySelect && otherCategoryContainer && otherCategoryInput) {
        categorySelect.addEventListener('change', function() {
            if (this.value === 'Other') {
                otherCategoryContainer.style.display = 'block';
                otherCategoryInput.setAttribute('required', 'required');
            } else {
                otherCategoryContainer.style.display = 'none';
                otherCategoryInput.removeAttribute('required');
            }
        });

        // Custom form submission to handle the "Other" category
        scrapeForm.addEventListener('submit', function(e) {
            if (categorySelect.value === 'Other' && otherCategoryInput.value.trim()) {
                e.preventDefault();
                
                // Create a new option in the select
                const newOption = document.createElement('option');
                newOption.value = otherCategoryInput.value.trim();
                newOption.text = otherCategoryInput.value.trim();
                newOption.selected = true;
                
                // Add the new option to the select
                categorySelect.appendChild(newOption);
                
                // Hide the "Other" input
                otherCategoryContainer.style.display = 'none';
                
                // Submit the form
                scrapeForm.submit();
            }
        });
    }

    // Handle document deletion
    const deleteButtons = document.querySelectorAll('.delete-doc');
    
    deleteButtons.forEach(button => {
        button.addEventListener('click', function(e) {
            e.preventDefault();
            const docId = this.getAttribute('data-id');
            
            if (confirm('Are you sure you want to delete this document?')) {
                fetch(`/api/delete/${docId}`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    }
                })
                .then(response => response.json())
                .then(data => {
                    if (data.status === 'success') {
                        // Remove the item from the DOM
                        this.closest('.list-group-item').remove();
                        
                        // Update the count in the badge
                        const countBadge = document.querySelector('.card-header .badge');
                        if (countBadge) {
                            const currentCount = parseInt(countBadge.textContent);
                            countBadge.textContent = currentCount - 1;
                        }
                        
                        // If no more items, show empty state
                        const listGroup = document.querySelector('.list-group');
                        if (listGroup && listGroup.children.length === 0) {
                            const cardBody = listGroup.closest('.card-body');
                            if (cardBody) {
                                cardBody.innerHTML = `
                                <div class="text-center py-4">
                                    <i class="fas fa-inbox fa-3x mb-3 text-body-secondary"></i>
                                    <p class="text-body-secondary">No content has been scraped yet.</p>
                                    <p class="small text-body-secondary">Use the form on the left to scrape technical documentation.</p>
                                </div>
                                `;
                            }
                        }
                    } else {
                        alert('Error deleting document: ' + data.message);
                    }
                })
                .catch(error => {
                    console.error('Error:', error);
                    alert('An error occurred while deleting the document.');
                });
            }
        });
    });
    
    // Add tooltips to any elements with data-bs-toggle="tooltip"
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function(tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });
});
