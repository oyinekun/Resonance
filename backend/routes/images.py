"""Image upload and serving routes for the Flask backend."""
import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional
from flask import Blueprint, request, jsonify, current_app, send_from_directory
from werkzeug.utils import secure_filename
from routes.auth import require_auth, require_role

logger = logging.getLogger(__name__)

images_bp = Blueprint("images", __name__)

# Configuration
UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", "uploads/images")
MAX_FILE_SIZE = int(os.getenv("MAX_FILE_SIZE", "10485760"))  # 10MB
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

# Ensure upload directory exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename: str) -> bool:
    """Check if file extension is allowed."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_filename(original_filename: str) -> str:
    """Generate unique filename."""
    ext = original_filename.rsplit(".", 1)[1].lower()
    unique_id = uuid.uuid4().hex[:12]
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    return f"{timestamp}-{unique_id}.{ext}"

@images_bp.route("/api/images/upload", methods=["POST"])
@require_auth
def upload_image():
    """Upload an image file."""
    try:
        if "file" not in request.files:
            return jsonify({"error": "No file provided"}), 400
        
        file = request.files["file"]
        if file.filename == "":
            return jsonify({"error": "No file selected"}), 400
        
        if not allowed_file(file.filename):
            return jsonify({"error": "File type not allowed"}), 400
        
        # Check file size
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)
        
        if file_size > MAX_FILE_SIZE:
            return jsonify({"error": f"File too large. Max size: {MAX_FILE_SIZE // 1024 // 1024}MB"}), 400
        
        # Generate unique filename
        filename = generate_filename(file.filename)
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        
        # Save file
        file.save(filepath)
        
        # Generate URL
        base_url = request.host_url.rstrip('/')
        image_url = f"{base_url}/api/images/files/{filename}"
        
        # Return Sanity-compatible format
        image_ref = f"image-{uuid.uuid4().hex[:16]}-{filename}"
        
        logger.info(f"Uploaded image: {filename}")
        
        return jsonify({
            "success": True,
            "image": {
                "asset": {
                    "_ref": image_ref,
                    "_type": "reference"
                },
                "url": image_url,
                "filename": filename,
                "originalFilename": file.filename,
                "size": file_size,
                "width": None,  # Could be populated with PIL
                "height": None
            }
        }), 201
        
    except Exception as e:
        logger.error(f"Image upload error: {e}")
        return jsonify({"error": "Failed to upload image", "message": str(e)}), 500


@images_bp.route("/api/images/files/<filename>", methods=["GET"])
def serve_image(filename: str):
    """Serve uploaded image file."""
    try:
        # Security: prevent directory traversal
        filename = secure_filename(filename)
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        
        if not os.path.exists(filepath):
            return jsonify({"error": "Image not found"}), 404
        
        return send_from_directory(UPLOAD_FOLDER, filename)
        
    except Exception as e:
        logger.error(f"Image serve error: {e}")
        return jsonify({"error": "Failed to serve image"}), 500


@images_bp.route("/api/images/<image_ref>", methods=["DELETE"])
@require_role("admin", "editor")
def delete_image(image_ref: str):
    """Delete an uploaded image."""
    try:
        # Extract filename from image_ref (format: image-xxx-filename.ext)
        parts = image_ref.split('-', 2)
        if len(parts) < 3:
            return jsonify({"error": "Invalid image reference"}), 400
        
        filename = parts[2]
        filename = secure_filename(filename)
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        
        if os.path.exists(filepath):
            os.remove(filepath)
            logger.info(f"Deleted image: {filename}")
            return jsonify({"success": True, "message": "Image deleted"})
        else:
            return jsonify({"error": "Image not found"}), 404
            
    except Exception as e:
        logger.error(f"Image delete error: {e}")
        return jsonify({"error": "Failed to delete image"}), 500