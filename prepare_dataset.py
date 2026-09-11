import os
import shutil
import argparse


def copy_images(src_folder, dst_folder):
    os.makedirs(dst_folder, exist_ok=True)

    count = 0

    for filename in os.listdir(src_folder):
        source = os.path.join(src_folder, filename)

        if os.path.isfile(source):
            extension = os.path.splitext(filename)[1].lower()

            if extension in [".jpg", ".jpeg", ".png", ".bmp", ".webp"]:
                destination = os.path.join(dst_folder, filename)
                shutil.copy2(source, destination)
                count += 1

    return count


def prepare_dataset(src, out):
    casting_data = os.path.join(src, "casting_data")

    train_def = os.path.join(casting_data, "train", "def_front")
    train_ok = os.path.join(casting_data, "train", "ok_front")

    test_def = os.path.join(casting_data, "test", "def_front")
    test_ok = os.path.join(casting_data, "test", "ok_front")

    required = [
        train_def,
        train_ok,
        test_def,
        test_ok
    ]

    for folder in required:
        if not os.path.exists(folder):
            print(f"ERROR: Folder not found:")
            print(folder)
            return

    # Training data
    defective_train = os.path.join(out, "train", "defective")
    non_defective_train = os.path.join(out, "train", "non_defective")

    # Validation data
    defective_val = os.path.join(out, "val", "defective")
    non_defective_val = os.path.join(out, "val", "non_defective")

    train_def_count = copy_images(train_def, defective_train)
    train_ok_count = copy_images(train_ok, non_defective_train)

    val_def_count = copy_images(test_def, defective_val)
    val_ok_count = copy_images(test_ok, non_defective_val)

    print("\nDataset preparation completed!")
    print("--------------------------------")
    print(f"Training defective:     {train_def_count}")
    print(f"Training non-defective: {train_ok_count}")
    print(f"Validation defective:   {val_def_count}")
    print(f"Validation non-defective: {val_ok_count}")
    print("--------------------------------")
    print(f"Dataset created at: {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--src",
        required=True,
        help="Source folder containing casting_data"
    )

    parser.add_argument(
        "--out",
        required=True,
        help="Output dataset folder"
    )

    args = parser.parse_args()

    prepare_dataset(args.src, args.out)