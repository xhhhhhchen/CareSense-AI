FROM node:20-alpine

WORKDIR /app

# Copy package configuration files and install dependencies
COPY package*.json ./
RUN npm install

# Copy the rest of the application files
COPY . .

# Expose Next.js default port
EXPOSE 3000

# Start in development mode with hot-reloading
CMD ["npm", "run", "dev"]
