-- AlterEnum
ALTER TYPE "message_status" ADD VALUE 'awaiting_layout';

-- AlterTable
ALTER TABLE "attachments" ADD COLUMN     "analysis" JSONB;

-- AlterTable
ALTER TABLE "messages" ADD COLUMN     "pending_layout" JSONB;
